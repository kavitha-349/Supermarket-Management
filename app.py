from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static")
)

app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-change-in-prod")


@app.context_processor
def inject_logged_in_user():
    return {
        "current_user_name": session.get("user_name"),
        "current_admin_name": session.get("admin_name"),
        "current_user_role": session.get("role"),
    }


def get_db():
    return mysql.connector.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"),
        user=os.environ.get("MYSQL_USER", "root"),
        password=os.environ.get("MYSQL_PASSWORD", "Kavi@1234"),
        database=os.environ.get("MYSQL_DB", "supermarket_db1")
    )


def user_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please login first.", "warning")
            return redirect(url_for("user_login", next=request.full_path if request.query_string else request.path))
        return function(*args, **kwargs)
    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session and session.get("role") != "admin":
            flash("Admin login required.", "warning")
            return redirect(url_for("user_login"))
        return function(*args, **kwargs)
    return wrapper


def role_required(allowed_roles):
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                flash("Please login first.", "warning")
                return redirect(url_for("user_login"))
            if session.get("role") not in allowed_roles:
                flash("Access denied for your role.", "danger")
                return redirect(url_for("home"))
            return function(*args, **kwargs)
        return wrapper
    return decorator


def get_guest_cart():
    raw = session.get("guest_cart", {})
    if not isinstance(raw, dict):
        return {}
    cleaned = {}
    for k, v in raw.items():
        try:
            qty = int(v)
            if qty > 0:
                cleaned[str(int(k))] = qty
        except (ValueError, TypeError):
            continue
    return cleaned


def save_guest_cart(cart_dict):
    session["guest_cart"] = {str(k): int(v) for k, v in cart_dict.items() if int(v) > 0}
    session.modified = True


def sync_guest_cart_to_db(db, cursor, user_id):
    guest_cart = get_guest_cart()
    if not guest_cart:
        return
    for pid_str, qty in guest_cart.items():
        pid = int(pid_str)
        cursor.execute("SELECT stock_quantity FROM products WHERE id = %s", (pid,))
        prod = cursor.fetchone()
        if prod and int(prod["stock_quantity"]) > 0:
            max_qty = int(prod["stock_quantity"])
            safe_qty = min(int(qty), max_qty)
            cursor.execute("""
                INSERT INTO cart (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE quantity = LEAST(quantity + VALUES(quantity), %s)
            """, (user_id, pid, safe_qty, max_qty))
    session.pop("guest_cart", None)
    session.modified = True


def is_safe_next_url(next_url):
    if not next_url:
        return False
    return next_url.startswith("/") and not next_url.startswith("//")


@app.route("/")
def home():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.id DESC
        """)
        products = cursor.fetchall()
        return render_template("index.html", products=products)
    finally:
        cursor.close()
        db.close()


@app.route("/register", methods=["GET", "POST"])
def user_register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = generate_password_hash(request.form["password"])
        phone = request.form.get("phone", "").strip()

        db = get_db()
        cursor = db.cursor()
        try:
            cursor.execute("""
                INSERT INTO users (name, email, password, phone, role)
                VALUES (%s, %s, %s, %s, 'customer')
            """, (name, email, password, phone))
            db.commit()
            flash("Registration successful. Please login.", "success")
            return redirect(url_for("user_login"))
        except mysql.connector.IntegrityError:
            db.rollback()
            flash("Email already registered.", "danger")
        finally:
            cursor.close()
            db.close()

    return render_template("register.html")


app.add_url_rule("/register", endpoint="register", view_func=user_register, methods=["GET", "POST"])


@app.route("/login", methods=["GET", "POST"])
def user_login():
    next_url = request.args.get("next") or request.form.get("next")

    if request.method == "POST":
        selected_role = (request.form.get("role") or "customer").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        cursor = db.cursor(dictionary=True)
        try:
            if selected_role == "admin":
                username = (request.form.get("username") or request.form.get("email") or "").strip()
                cursor.execute("SELECT * FROM admins WHERE username = %s", (username,))
                admin = cursor.fetchone()
                if admin and check_password_hash(admin["password"], password):
                    session.clear()
                    session["admin_id"] = admin["id"]
                    session["admin_name"] = admin["username"]
                    session["role"] = "admin"
                    return redirect(url_for("admin_dashboard"))
            else:
                email = (request.form.get("email") or "").strip().lower()
                cursor.execute("SELECT * FROM users WHERE LOWER(email) = %s", (email,))
                user = cursor.fetchone()
                actual_role = (user.get("role") or "customer").strip().lower() if user else ""

                if user and check_password_hash(user["password"], password) and actual_role == selected_role:
                    preserved_guest_cart = get_guest_cart()
                    session.clear()
                    session["user_id"] = user["id"]
                    session["user_name"] = user["name"]
                    session["role"] = actual_role

                    if preserved_guest_cart and actual_role == "customer":
                        session["guest_cart"] = preserved_guest_cart
                        sync_guest_cart_to_db(db, cursor, user["id"])
                        db.commit()

                    if actual_role == "employee":
                        return redirect(url_for("employee_dashboard"))
                    if actual_role == "supplier":
                        return redirect(url_for("supplier_dashboard"))
                    if is_safe_next_url(next_url):
                        return redirect(next_url)
                    return redirect(url_for("products"))
        finally:
            cursor.close()
            db.close()

        flash("Invalid credentials for the selected role.", "danger")

    return render_template("login.html", next_url=next_url)


app.add_url_rule("/login", endpoint="login", view_func=user_login, methods=["GET", "POST"])


@app.route("/category")
def category():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.name ASC
        """)
        all_products = cursor.fetchall()

        cursor.execute("SELECT id, category_name FROM categories ORDER BY category_name")
        categories = cursor.fetchall()

        return render_template("category.html", products=all_products, categories=categories)
    finally:
        cursor.close()
        db.close()


@app.route("/profile", methods=["GET", "POST"])
@user_required
def user_dashboard():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    user_id = session["user_id"]

    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip().lower()
            new_password = request.form.get("password", "").strip()

            if not name or not email:
                flash("Name and Email are required.", "danger")
                return redirect(url_for("user_dashboard"))

            cursor.execute("SELECT id FROM users WHERE LOWER(email) = %s AND id != %s", (email, user_id))
            if cursor.fetchone():
                flash("Email already used by another account.", "danger")
                return redirect(url_for("user_dashboard"))

            if new_password:
                pw_hash = generate_password_hash(new_password)
                cursor.execute("""
                    UPDATE users
                    SET name = %s, phone = %s, email = %s, password = %s
                    WHERE id = %s
                """, (name, phone, email, pw_hash, user_id))
            else:
                cursor.execute("""
                    UPDATE users
                    SET name = %s, phone = %s, email = %s
                    WHERE id = %s
                """, (name, phone, email, user_id))

            db.commit()
            session["user_name"] = name
            flash("Profile updated successfully.", "success")
            return redirect(url_for("user_dashboard"))

        cursor.execute("SELECT id, name, email, phone FROM users WHERE id = %s", (user_id,))
        customer_info = cursor.fetchone() or {}

        cursor.execute("""
            SELECT
                p.name AS product_name,
                p.unit,
                SUM(oi.quantity) AS total_qty,
                SUM(oi.subtotal) AS total_spent,
                MAX(o.order_date) AS last_ordered_at
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            LEFT JOIN products p ON oi.product_id = p.id
            WHERE o.user_id = %s
            GROUP BY oi.product_id, p.name, p.unit
            ORDER BY last_ordered_at DESC
        """, (user_id,))
        purchased_items = cursor.fetchall()

        return render_template(
            "profile.html",
            customer_info=customer_info,
            purchased_items=purchased_items
        )
    finally:
        cursor.close()
        db.close()


@app.route("/employee/dashboard", methods=["GET", "POST"])
@role_required(["employee"])
def employee_dashboard():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    emp_id = session["user_id"]
    try:
        if request.method == "POST":
            action = request.form.get("action")

            if action == "update_profile":
                name = request.form["name"].strip()
                phone = request.form.get("phone", "").strip()
                cursor.execute("""
                    UPDATE users SET name = %s, phone = %s WHERE id = %s
                """, (name, phone, emp_id))
                db.commit()
                session["user_name"] = name
                flash("Profile updated successfully.", "success")
                return redirect(url_for("employee_dashboard"))

            elif action == "apply_leave":
                att_date = request.form.get("att_date", "").strip()
                reason = request.form.get("reason", "").strip()
                if not att_date or not reason:
                    flash("Please select a leave date and enter a reason.", "danger")
                    return redirect(url_for("employee_dashboard"))

                cursor.execute("""
                    INSERT INTO employee_attendance (employee_id, att_date, status, reason)
                    VALUES (%s, %s, 'Pending Leave', %s)
                    ON DUPLICATE KEY UPDATE
                        status = CASE WHEN status = 'Leave' THEN 'Leave' ELSE 'Pending Leave' END,
                        reason = VALUES(reason)
                """, (emp_id, att_date, reason))
                db.commit()
                flash("Leave request sent to Admin for approval.", "success")
                return redirect(url_for("employee_dashboard"))

        cursor.execute("SELECT * FROM users WHERE id = %s", (emp_id,))
        employee = cursor.fetchone() or {}

        cursor.execute("""
            SELECT att_date, status, reason
            FROM employee_attendance
            WHERE employee_id = %s
            ORDER BY att_date DESC
        """, (emp_id,))
        attendance_rows = cursor.fetchall()

        leave_days = sum(1 for r in attendance_rows if r["status"] == "Leave")
        pending_leave_days = sum(1 for r in attendance_rows if r["status"] == "Pending Leave")

        monthly_salary = Decimal(str(employee.get("monthly_salary") or 0))
        salary_paid = Decimal(str(employee.get("salary_paid") or 0))
        per_day_salary = monthly_salary / Decimal("30")
        leave_deduction = (per_day_salary * Decimal(str(leave_days))).quantize(Decimal("0.01"))
        earned_after_leave = (monthly_salary - leave_deduction).quantize(Decimal("0.01"))
        remaining_salary = max(Decimal("0.00"), (earned_after_leave - salary_paid).quantize(Decimal("0.01")))

        return render_template(
            "employee/dashboard.html",
            employee=employee,
            attendance_rows=attendance_rows,
            leave_days=leave_days,
            pending_leave_days=pending_leave_days,
            monthly_salary=monthly_salary,
            salary_paid=salary_paid,
            leave_deduction=leave_deduction,
            remaining_salary=remaining_salary
        )
    finally:
        cursor.close()
        db.close()


@app.route("/employee/attendance-leave", methods=["GET", "POST"])
@role_required(["employee"])
def employee_attendance_leave():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    emp_id = session["user_id"]
    now_time = datetime.now().strftime("%I:%M %p")
    today_date = datetime.now().strftime("%Y-%m-%d")

    try:
        if request.method == "POST":
            action = request.form.get("action")

            if action == "mark_attendance":
                att_date = request.form.get("att_date", "").strip() or today_date
                status = request.form.get("status", "Present").strip()
                if status not in ("Present", "Half Day"):
                    status = "Present"
                reason = request.form.get("reason", "").strip() or "Shift Check-In"

                cursor.execute("""
                    INSERT INTO employee_attendance (employee_id, att_date, status, reason, check_in)
                    VALUES (%s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        status = VALUES(status),
                        reason = VALUES(reason),
                        check_in = COALESCE(check_in, VALUES(check_in))
                """, (emp_id, att_date, status, reason, now_time))
                db.commit()
                flash(f"Attendance marked ({status}) at {now_time}.", "success")
                return redirect(url_for("employee_attendance_leave"))

            elif action == "logout_shift":
                att_date = request.form.get("att_date", "").strip() or today_date
                cursor.execute("""
                    UPDATE employee_attendance
                    SET check_out = %s
                    WHERE employee_id = %s AND att_date = %s
                """, (now_time, emp_id, att_date))
                db.commit()
                flash(f"Shift logout recorded at {now_time}.", "success")
                return redirect(url_for("employee_attendance_leave"))

            elif action == "apply_leave":
                att_date = request.form.get("att_date", "").strip()
                reason = request.form.get("reason", "").strip()
                leave_type = request.form.get("leave_type", "Leave").strip()
                if not att_date or not reason:
                    flash("Please select a date and enter a reason.", "danger")
                    return redirect(url_for("employee_attendance_leave"))

                target_status = "Holiday" if leave_type == "Holiday" else "Pending Leave"
                cursor.execute("""
                    INSERT INTO employee_attendance (employee_id, att_date, status, reason)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        status = CASE WHEN status = 'Leave' THEN 'Leave' ELSE VALUES(status) END,
                        reason = VALUES(reason)
                """, (emp_id, att_date, target_status, reason))
                db.commit()
                if target_status == "Holiday":
                    flash("Holiday recorded (no salary deduction).", "success")
                else:
                    flash("Leave request sent to Admin for approval.", "success")
                return redirect(url_for("employee_attendance_leave"))

        cursor.execute("SELECT * FROM users WHERE id = %s", (emp_id,))
        employee = cursor.fetchone() or {}

        cursor.execute("""
            SELECT att_date, status, reason, check_in, check_out
            FROM employee_attendance
            WHERE employee_id = %s
            ORDER BY att_date DESC
        """, (emp_id,))
        attendance_rows = cursor.fetchall()

        leave_days = sum(1 for r in attendance_rows if r["status"] == "Leave")
        pending_leave_days = sum(1 for r in attendance_rows if r["status"] == "Pending Leave")

        monthly_salary = Decimal(str(employee.get("monthly_salary") or 0))
        salary_paid = Decimal(str(employee.get("salary_paid") or 0))
        per_day_salary = monthly_salary / Decimal("30")
        leave_deduction = (per_day_salary * Decimal(str(leave_days))).quantize(Decimal("0.01"))
        earned_after_leave = (monthly_salary - leave_deduction).quantize(Decimal("0.01"))
        remaining_salary = max(Decimal("0.00"), (earned_after_leave - salary_paid).quantize(Decimal("0.01")))

        return render_template(
            "employee/attendance_leave.html",
            employee=employee,
            attendance_rows=attendance_rows,
            leave_days=leave_days,
            pending_leave_days=pending_leave_days,
            monthly_salary=monthly_salary,
            salary_paid=salary_paid,
            leave_deduction=leave_deduction,
            remaining_salary=remaining_salary
        )
    finally:
        cursor.close()
        db.close()


@app.route("/supplier/dashboard", methods=["GET", "POST"])
@role_required(["supplier"])
def supplier_dashboard():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            category_id = request.form.get("category_id") or None
            price = Decimal(request.form.get("price") or "0")
            stock_quantity = int(request.form.get("stock_quantity") or 0)
            unit = request.form.get("unit", "").strip() or "piece"
            image = request.form.get("image", "").strip()
            description = request.form.get("description", "").strip()

            if not name or price <= 0 or stock_quantity <= 0:
                flash("Please enter valid product name, price, and quantity.", "danger")
                return redirect(url_for("supplier_dashboard"))

            cursor.execute("""
                INSERT INTO products
                (name, category_id, description, price, stock_quantity, unit, image)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (name, category_id, description, price, stock_quantity, unit, image))
            product_id = cursor.lastrowid

            cursor.execute("""
                INSERT INTO stock_history (product_id, change_type, quantity, note)
                VALUES (%s, 'IN', %s, %s)
            """, (product_id, stock_quantity, f"Supplier entry ({session.get('user_name') or 'Supplier'})"))

            db.commit()
            flash("Product details submitted successfully.", "success")
            return redirect(url_for("supplier_dashboard"))

        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.id DESC
        """)
        products = cursor.fetchall()

        cursor.execute("SELECT id, category_name FROM categories ORDER BY category_name")
        categories = cursor.fetchall()

        return render_template(
            "supplier/dashboard.html",
            products=products,
            categories=categories
        )
    except Exception:
        db.rollback()
        flash("Unable to save product details.", "danger")
        return redirect(url_for("supplier_dashboard"))
    finally:
        cursor.close()
        db.close()


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        db = get_db()
        cursor = db.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM admins WHERE username=%s", (username,))
            admin = cursor.fetchone()
        finally:
            cursor.close()
            db.close()

        if admin and check_password_hash(admin["password"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["username"]
            session["role"] = "admin"
            return redirect(url_for("admin_dashboard"))

        flash("Invalid admin credentials.", "danger")

    return render_template("admin/login.html")


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    db = get_db()
    cursor = db.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                COUNT(*) AS total_products,
                COALESCE(SUM(stock_quantity), 0) AS total_stock
            FROM products
        """)
        product_data = cursor.fetchone()

        cursor.execute("""
            SELECT
                DATE(order_date) AS sale_day,
                COUNT(*) AS order_count,
                COALESCE(SUM(total_amount), 0) AS day_total
            FROM orders
            WHERE DATE(order_date) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
            GROUP BY DATE(order_date)
            ORDER BY sale_day ASC
        """)
        daily_sales = cursor.fetchall()

        cursor.execute("""
            SELECT
                COALESCE(SUM(CASE
                    WHEN DATE(order_date) = CURDATE()
                    THEN total_amount ELSE 0
                END), 0) AS today_sales,
                COALESCE(SUM(CASE
                    WHEN DATE(order_date) = DATE_SUB(CURDATE(), INTERVAL 1 DAY)
                    THEN total_amount ELSE 0
                END), 0) AS yesterday_sales,
                COALESCE(SUM(CASE
                    WHEN YEAR(order_date) = YEAR(CURDATE())
                     AND MONTH(order_date) = MONTH(CURDATE())
                    THEN total_amount ELSE 0
                END), 0) AS this_month_sales,
                COALESCE(SUM(CASE
                    WHEN YEAR(order_date) = YEAR(DATE_SUB(CURDATE(), INTERVAL 1 MONTH))
                     AND MONTH(order_date) = MONTH(DATE_SUB(CURDATE(), INTERVAL 1 MONTH))
                    THEN total_amount ELSE 0
                END), 0) AS last_month_sales,
                COALESCE(SUM(CASE
                    WHEN YEAR(order_date) = YEAR(CURDATE())
                    THEN total_amount ELSE 0
                END), 0) AS this_year_sales,
                COALESCE(SUM(CASE
                    WHEN YEAR(order_date) = YEAR(DATE_SUB(CURDATE(), INTERVAL 1 YEAR))
                    THEN total_amount ELSE 0
                END), 0) AS last_year_sales
            FROM orders
        """)
        period_row = cursor.fetchone() or {}
        today_sales = period_row.get("today_sales") or 0
        sales_periods = {
            "day": {
                "title": "Day Sales Comparison",
                "badge": "Today vs. Yesterday",
                "left_icon": "#ico-sun",
                "left_label": "Today's Sales",
                "left_value": float(period_row.get("today_sales") or 0),
                "right_icon": "#ico-moon",
                "right_label": "Yesterday's Sales",
                "right_value": float(period_row.get("yesterday_sales") or 0),
                "left_color": "#0f172a",
                "right_color": "#94a3b8"
            },
            "month": {
                "title": "Month Sales Comparison",
                "badge": "This Month vs. Last Month",
                "left_icon": "#ico-calendar",
                "left_label": "This Month Sales",
                "left_value": float(period_row.get("this_month_sales") or 0),
                "right_icon": "#ico-history",
                "right_label": "Last Month Sales",
                "right_value": float(period_row.get("last_month_sales") or 0),
                "left_color": "#111827",
                "right_color": "#cbd5e1"
            },
            "year": {
                "title": "Year Sales Comparison",
                "badge": "This Year vs. Last Year",
                "left_icon": "#ico-calendar-range",
                "left_label": "This Year Sales",
                "left_value": float(period_row.get("this_year_sales") or 0),
                "right_icon": "#ico-clock",
                "right_label": "Last Year Sales",
                "right_value": float(period_row.get("last_year_sales") or 0),
                "left_color": "#1e293b",
                "right_color": "#e2e8f0"
            }
        }

        cursor.execute("""
            SELECT id, name, email, phone
            FROM users WHERE role = 'supplier' ORDER BY id DESC
        """)
        suppliers_list = cursor.fetchall()

        cursor.execute("""
            SELECT id, name, email, phone, monthly_salary, salary_paid
            FROM users WHERE role = 'employee' ORDER BY id DESC
        """)
        employees_list = cursor.fetchall()

        cursor.execute("""
            SELECT ea.employee_id, ea.att_date, ea.status, ea.reason, ea.check_in, ea.check_out, u.name AS employee_name
            FROM employee_attendance ea
            JOIN users u ON ea.employee_id = u.id
            ORDER BY ea.att_date DESC
            LIMIT 50
        """)
        attendance_records = cursor.fetchall()

        today_present_count = sum(
            1 for r in attendance_records
            if str(r.get("att_date")) == datetime.now().strftime("%Y-%m-%d") and r.get("status") in ("Present", "Half Day")
        )

        cursor.execute("""
            SELECT
                u.id,
                u.name,
                u.email,
                u.phone,
                COUNT(o.id) AS total_orders,
                COALESCE(SUM(o.total_amount), 0) AS total_spent,
                MAX(o.order_date) AS last_order_date
            FROM users u
            LEFT JOIN orders o ON u.id = o.user_id
            WHERE u.role = 'customer'
            GROUP BY u.id, u.name, u.email, u.phone
            ORDER BY total_orders DESC, u.id DESC
        """)
        customer_details = cursor.fetchall()

        cursor.execute("""
            SELECT
                p.id,
                p.name,
                p.price,
                p.stock_quantity,
                p.unit,
                COALESCE(SUM(oi.quantity), 0) AS sold_qty,
                COALESCE(SUM(oi.subtotal), 0) AS sold_revenue
            FROM products p
            LEFT JOIN order_items oi ON p.id = oi.product_id
            GROUP BY p.id, p.name, p.price, p.stock_quantity, p.unit
            ORDER BY sold_qty DESC, p.id DESC
        """)
        product_sales_summary = cursor.fetchall()

        cursor.execute("""
            SELECT o.id, o.order_date, o.total_amount, o.status, u.name AS customer_name
            FROM orders o
            LEFT JOIN users u ON o.user_id = u.id
            WHERE LOWER(o.status) != 'delivered'
            ORDER BY o.order_date DESC
            LIMIT 30
        """)
        pending_orders = cursor.fetchall()

        return render_template(
            "admin/dashboard.html",
            product_data=product_data,
            today_sales=today_sales,
            daily_sales=daily_sales,
            sales_periods=sales_periods,
            suppliers_list=suppliers_list,
            employees_list=employees_list,
            attendance_records=attendance_records,
            today_present_count=today_present_count,
            customer_details=customer_details,
            product_sales_summary=product_sales_summary,
            pending_orders=pending_orders
        )
    finally:
        cursor.close()
        db.close()


@app.route("/admin/create-supplier", methods=["GET", "POST"])
@admin_required
def admin_create_supplier():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if request.method == "POST":
            name = request.form["name"].strip()
            email = request.form["email"].strip().lower()
            raw_password = request.form["password"]
            phone = request.form.get("phone", "").strip()
            pw_hash = generate_password_hash(raw_password)

            cursor.execute("""
                INSERT INTO users (name, email, password, phone, role, monthly_salary, salary_paid, approved_by_admin)
                VALUES (%s, %s, %s, %s, 'supplier', 0.00, 0.00, 1)
            """, (name, email, pw_hash, phone))
            db.commit()
            flash(f"Supplier account created for {email}.", "success")
            return redirect(url_for("admin_create_supplier"))

        cursor.execute("""
            SELECT id, name, email, phone
            FROM users WHERE role = 'supplier' ORDER BY id DESC
        """)
        suppliers = cursor.fetchall()
        return render_template("admin/create_supplier.html", suppliers=suppliers)
    except mysql.connector.IntegrityError:
        db.rollback()
        flash("This email already exists.", "danger")
        return redirect(url_for("admin_create_supplier"))
    finally:
        cursor.close()
        db.close()


@app.route("/admin/create-employee", methods=["GET", "POST"])
@admin_required
def admin_create_employee_page():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if request.method == "POST":
            name = request.form["name"].strip()
            email = request.form["email"].strip().lower()
            raw_password = request.form["password"]
            phone = request.form.get("phone", "").strip()
            monthly_salary = Decimal(request.form.get("monthly_salary") or "15000")
            pw_hash = generate_password_hash(raw_password)

            cursor.execute("""
                INSERT INTO users (name, email, password, phone, role, monthly_salary, salary_paid, approved_by_admin)
                VALUES (%s, %s, %s, %s, 'employee', %s, 0.00, 1)
            """, (name, email, pw_hash, phone, monthly_salary))
            db.commit()
            flash(f"Employee account created for {email}.", "success")
            return redirect(url_for("admin_create_employee_page"))

        cursor.execute("""
            SELECT id, name, email, phone, monthly_salary, salary_paid
            FROM users WHERE role = 'employee' ORDER BY id DESC
        """)
        employees = cursor.fetchall()
        return render_template("admin/create_employee.html", employees=employees)
    except mysql.connector.IntegrityError:
        db.rollback()
        flash("This email already exists.", "danger")
        return redirect(url_for("admin_create_employee_page"))
    finally:
        cursor.close()
        db.close()


@app.route("/admin/leave-accept", methods=["GET", "POST"])
@admin_required
def admin_leave_accept():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if request.method == "POST":
            action = request.form.get("action")

            if action == "decide_leave":
                emp_id = int(request.form["employee_id"])
                att_date = request.form["att_date"]
                decision = request.form["decision"]

                if decision == "approve":
                    cursor.execute("""
                        UPDATE employee_attendance
                        SET status = 'Leave'
                        WHERE employee_id = %s AND att_date = %s
                    """, (emp_id, att_date))
                    flash("Leave accepted.", "success")
                elif decision == "reject":
                    cursor.execute("""
                        UPDATE employee_attendance
                        SET status = 'Present'
                        WHERE employee_id = %s AND att_date = %s
                    """, (emp_id, att_date))
                    flash("Leave rejected.", "info")

                db.commit()
                return redirect(url_for("admin_leave_accept"))

            elif action == "update_attendance":
                emp_id = int(request.form["employee_id"])
                att_date = request.form["att_date"]
                status = request.form["status"]
                reason = request.form.get("reason", "").strip()
                salary_paid_input = request.form.get("salary_paid", "").strip()

                cursor.execute("""
                    INSERT INTO employee_attendance (employee_id, att_date, status, reason)
                    VALUES (%s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE status = VALUES(status), reason = VALUES(reason)
                """, (emp_id, att_date, status, reason))

                if salary_paid_input != "":
                    cursor.execute("""
                        UPDATE users SET salary_paid = %s WHERE id = %s AND role = 'employee'
                    """, (Decimal(salary_paid_input), emp_id))

                db.commit()
                flash("Attendance & salary updated.", "success")
                return redirect(url_for("admin_leave_accept"))

        cursor.execute("""
            SELECT id, name, email
            FROM users WHERE role = 'employee' ORDER BY name ASC
        """)
        employees = cursor.fetchall()

        cursor.execute("""
            SELECT ea.employee_id, ea.att_date, ea.status, ea.reason, u.name AS employee_name
            FROM employee_attendance ea
            JOIN users u ON ea.employee_id = u.id
            WHERE ea.status = 'Pending Leave'
            ORDER BY ea.att_date ASC
        """)
        pending_leaves = cursor.fetchall()

        cursor.execute("""
            SELECT ea.employee_id, ea.att_date, ea.status, ea.reason, u.name AS employee_name
            FROM employee_attendance ea
            JOIN users u ON ea.employee_id = u.id
            ORDER BY ea.att_date DESC
            LIMIT 40
        """)
        all_attendance = cursor.fetchall()

        return render_template(
            "admin/leave_accept.html",
            employees=employees,
            pending_leaves=pending_leaves,
            all_attendance=all_attendance
        )
    finally:
        cursor.close()
        db.close()


@app.route("/admin/employees", methods=["GET", "POST"])
@admin_required
def admin_employees():
    return redirect(url_for("admin_create_employee_page"))


@app.route("/products")
def products():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.name ASC
        """)
        all_products = cursor.fetchall()

        cursor.execute("SELECT id, category_name FROM categories ORDER BY category_name")
        categories = cursor.fetchall()

        return render_template("products.html", products=all_products, categories=categories)
    finally:
        cursor.close()
        db.close()


@app.route("/product/<int:product_id>")
def product_details(product_id):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.id = %s
        """, (product_id,))
        product = cursor.fetchone()
    finally:
        cursor.close()
        db.close()

    if not product:
        flash("Product not found.")
        return redirect(url_for("products"))

    return render_template("product_details.html", product=product)


@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    try:
        quantity = int(request.form.get("quantity", 1))
    except (ValueError, TypeError):
        flash("Invalid quantity.")
        return redirect(url_for("product_details", product_id=product_id))

    if quantity < 1:
        flash("Quantity must be at least 1.")
        return redirect(url_for("product_details", product_id=product_id))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id, stock_quantity FROM products WHERE id = %s", (product_id,))
        product = cursor.fetchone()

        if not product:
            flash("Product not found.")
            return redirect(url_for("products"))

        stock_qty = int(product["stock_quantity"])
        if quantity > stock_qty:
            flash("Requested quantity exceeds available stock.")
            return redirect(url_for("product_details", product_id=product_id))

        if "user_id" in session:
            cursor.execute("""
                INSERT INTO cart (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE quantity = LEAST(quantity + VALUES(quantity), %s)
            """, (session["user_id"], product_id, quantity, stock_qty))
            db.commit()
        else:
            guest_cart = get_guest_cart()
            key = str(product_id)
            guest_cart[key] = min(guest_cart.get(key, 0) + quantity, stock_qty)
            save_guest_cart(guest_cart)

        flash("Added to cart.")
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to add item to cart.")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("cart"))


@app.route("/buy-now/<int:product_id>", methods=["POST"])
def buy_now(product_id):
    try:
        quantity = int(request.form.get("quantity", 1))
    except (ValueError, TypeError):
        flash("Invalid quantity.")
        return redirect(url_for("product_details", product_id=product_id))

    if quantity < 1:
        flash("Please select a valid quantity.")
        return redirect(url_for("product_details", product_id=product_id))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id, stock_quantity FROM products WHERE id = %s", (product_id,))
        product = cursor.fetchone()

        if not product:
            flash("Product not found.")
            return redirect(url_for("products"))

        stock_qty = int(product["stock_quantity"])
        if quantity > stock_qty:
            flash("Not enough stock available.")
            return redirect(url_for("product_details", product_id=product_id))

        if "user_id" in session:
            cursor.execute("""
                INSERT INTO cart (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE quantity = VALUES(quantity)
            """, (session["user_id"], product_id, quantity))
            db.commit()
            return redirect(url_for("checkout"))
        else:
            guest_cart = get_guest_cart()
            guest_cart[str(product_id)] = quantity
            save_guest_cart(guest_cart)
            flash("Please login to continue with Buy Now.")
            return redirect(url_for("user_login", next=url_for("checkout")))
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to process your request.")
        return redirect(url_for("products"))
    finally:
        cursor.close()
        db.close()


@app.route("/cart")
def cart():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if "user_id" in session:
            sync_guest_cart_to_db(db, cursor, session["user_id"])
            db.commit()

            cursor.execute("""
                SELECT
                    cart.id,
                    cart.quantity,
                    products.id AS product_id,
                    products.name,
                    products.price,
                    products.unit,
                    products.image,
                    products.stock_quantity,
                    (cart.quantity * products.price) AS subtotal
                FROM cart
                JOIN products ON cart.product_id = products.id
                WHERE cart.user_id = %s
            """, (session["user_id"],))
            cart_items = cursor.fetchall()
        else:
            guest_cart = get_guest_cart()
            cart_items = []
            for pid_str, qty in guest_cart.items():
                pid = int(pid_str)
                cursor.execute("SELECT * FROM products WHERE id = %s", (pid,))
                prod = cursor.fetchone()
                if prod:
                    safe_qty = min(int(qty), max(1, int(prod["stock_quantity"])))
                    price_dec = Decimal(str(prod["price"]))
                    subtotal_dec = (price_dec * Decimal(str(safe_qty))).quantize(Decimal("0.01"))
                    cart_items.append({
                        "id": pid,
                        "product_id": pid,
                        "quantity": safe_qty,
                        "name": prod["name"],
                        "price": prod["price"],
                        "unit": prod["unit"],
                        "image": prod["image"],
                        "stock_quantity": prod["stock_quantity"],
                        "subtotal": subtotal_dec
                    })

        total_amount = sum(
            (Decimal(str(item["subtotal"])) for item in cart_items),
            Decimal("0.00")
        )
        total_items = sum(int(item["quantity"]) for item in cart_items)

        return render_template(
            "cart.html",
            cart_items=cart_items,
            total_amount=total_amount,
            total_items=total_items
        )
    finally:
        cursor.close()
        db.close()


@app.route("/update-cart/<int:cart_id>", methods=["POST"])
def update_cart(cart_id):
    try:
        quantity = int(request.form.get("quantity", 0))
    except (ValueError, TypeError):
        flash("Invalid quantity.")
        return redirect(url_for("cart"))

    if quantity < 1:
        flash("Quantity must be at least 1.")
        return redirect(url_for("cart"))

    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if "user_id" in session:
            cursor.execute("""
                SELECT cart.id, products.stock_quantity
                FROM cart
                JOIN products ON cart.product_id = products.id
                WHERE cart.id = %s AND cart.user_id = %s
            """, (cart_id, session["user_id"]))
            item = cursor.fetchone()

            if not item:
                flash("Cart item not found.")
            elif quantity > item["stock_quantity"]:
                flash("Requested quantity is not available.")
            else:
                cursor.execute("""
                    UPDATE cart SET quantity = %s
                    WHERE id = %s AND user_id = %s
                """, (quantity, cart_id, session["user_id"]))
                db.commit()
                flash("Cart updated successfully.")
        else:
            cursor.execute("SELECT id, stock_quantity FROM products WHERE id = %s", (cart_id,))
            prod = cursor.fetchone()
            guest_cart = get_guest_cart()
            key = str(cart_id)
            if not prod or key not in guest_cart:
                flash("Cart item not found.")
            elif quantity > int(prod["stock_quantity"]):
                flash("Requested quantity is not available.")
            else:
                guest_cart[key] = quantity
                save_guest_cart(guest_cart)
                flash("Cart updated successfully.")
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to update cart.")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("cart"))


@app.route("/remove-cart/<int:cart_id>", methods=["POST"])
def remove_cart(cart_id):
    db = get_db()
    cursor = db.cursor()
    try:
        if "user_id" in session:
            cursor.execute("DELETE FROM cart WHERE id = %s AND user_id = %s", (cart_id, session["user_id"]))
            db.commit()
        else:
            guest_cart = get_guest_cart()
            guest_cart.pop(str(cart_id), None)
            save_guest_cart(guest_cart)
        flash("Product removed from cart.")
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to remove product.")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("cart"))


@app.route("/checkout", methods=["GET", "POST"])
@user_required
def checkout():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    user_id = session["user_id"]

    try:
        sync_guest_cart_to_db(db, cursor, user_id)
        db.commit()

        if request.method == "GET":
            cursor.execute("""
                SELECT
                    cart.id,
                    cart.quantity,
                    products.id AS product_id,
                    products.name,
                    products.price,
                    products.unit,
                    products.stock_quantity,
                    products.image,
                    (cart.quantity * products.price) AS subtotal
                FROM cart
                JOIN products ON cart.product_id = products.id
                WHERE cart.user_id = %s
            """, (user_id,))
            cart_items = cursor.fetchall()

            if not cart_items:
                flash("Your cart is empty.")
                return redirect(url_for("products"))

            total_amount = sum(
                (Decimal(str(item["subtotal"])) for item in cart_items),
                Decimal("0.00")
            )
            total_items = sum(item["quantity"] for item in cart_items)

            cursor.execute("""
                SELECT id, offer_name, discount_percentage, min_purchase
                FROM offers
                WHERE status = 'Active'
                  AND (start_date IS NULL OR start_date <= NOW())
                  AND (end_date IS NULL OR end_date >= NOW())
                  AND min_purchase <= %s
                ORDER BY discount_percentage ASC
            """, (total_amount,))
            offers = cursor.fetchall()

            return render_template(
                "checkout.html",
                cart_items=cart_items,
                total_amount=total_amount,
                total_items=total_items,
                offers=offers
            )

        db.start_transaction()
        cursor.execute("""
            SELECT
                cart.id AS cart_id,
                cart.product_id,
                cart.quantity,
                products.name,
                products.price,
                products.stock_quantity
            FROM cart
            JOIN products ON cart.product_id = products.id
            WHERE cart.user_id = %s
            FOR UPDATE
        """, (user_id,))
        cart_items = cursor.fetchall()

        if not cart_items:
            db.rollback()
            flash("Your cart is empty.")
            return redirect(url_for("products"))

        subtotal = Decimal("0.00")
        for item in cart_items:
            quantity = Decimal(str(item["quantity"]))
            stock = Decimal(str(item["stock_quantity"]))
            if quantity <= 0 or quantity > stock:
                db.rollback()
                flash("Insufficient stock for " + item["name"])
                return redirect(url_for("cart"))
            subtotal += Decimal(str(item["price"])) * quantity

        subtotal = subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        offer_id = request.form.get("offer_id")
        discount_percentage = Decimal("0.00")

        if offer_id:
            try:
                offer_id = int(offer_id)
            except (ValueError, TypeError):
                db.rollback()
                flash("Invalid offer selected.")
                return redirect(url_for("checkout"))

            cursor.execute("""
                SELECT id, discount_percentage, min_purchase
                FROM offers
                WHERE id = %s
                  AND status = 'Active'
                  AND (start_date IS NULL OR start_date <= NOW())
                  AND (end_date IS NULL OR end_date >= NOW())
                  AND min_purchase <= %s
                FOR UPDATE
            """, (offer_id, subtotal))
            offer = cursor.fetchone()

            if not offer:
                db.rollback()
                flash("This offer is not valid for your order.")
                return redirect(url_for("checkout"))

            discount_percentage = Decimal(str(offer["discount_percentage"]))
            if discount_percentage < 0 or discount_percentage > 100:
                db.rollback()
                flash("Invalid discount configuration.")
                return redirect(url_for("checkout"))
        else:
            offer_id = None

        discount_amount = (subtotal * discount_percentage / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        final_amount = subtotal - discount_amount

        cursor.execute("""
            INSERT INTO orders (
                user_id, total_amount, status, offer_id, discount_percentage, discount_amount
            )
            VALUES (%s, %s, 'Confirmed', %s, %s, %s)
        """, (user_id, final_amount, offer_id, discount_percentage, discount_amount))
        order_id = cursor.lastrowid

        for item in cart_items:
            quantity = Decimal(str(item["quantity"]))
            price = Decimal(str(item["price"]))
            item_subtotal = (quantity * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            cursor.execute("""
                INSERT INTO order_items (order_id, product_id, quantity, price, subtotal)
                VALUES (%s, %s, %s, %s, %s)
            """, (order_id, item["product_id"], quantity, price, item_subtotal))

            cursor.execute("""
                UPDATE products
                SET stock_quantity = stock_quantity - %s
                WHERE id = %s AND stock_quantity >= %s
            """, (quantity, item["product_id"], quantity))

            if cursor.rowcount != 1:
                raise Exception("Stock changed. Please try again.")

            cursor.execute("""
                INSERT INTO stock_history (product_id, change_type, quantity, note)
                VALUES (%s, %s, %s, %s)
            """, (item["product_id"], "Sale", -quantity, "Order #" + str(order_id)))

        cursor.execute("DELETE FROM cart WHERE user_id = %s", (user_id,))
        db.commit()
        flash("Order placed successfully! Order #" + str(order_id))
        return redirect(url_for("order_success", order_id=order_id))

    except Exception as error:
        db.rollback()
        print("Checkout Error:", error)
        flash("Unable to place order. Please check your cart and try again.")
        return redirect(url_for("cart"))
    finally:
        cursor.close()
        db.close()


@app.route("/my_orders")
@user_required
def my_orders():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT *
            FROM orders
            WHERE user_id=%s
            ORDER BY order_date DESC
        """, (session["user_id"],))
        orders = cursor.fetchall()
        return render_template("my_orders.html", orders=orders)
    finally:
        cursor.close()
        db.close()


@app.route("/order-success/<int:order_id>")
@user_required
def order_success(order_id):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT * FROM orders WHERE id = %s AND user_id = %s",
            (order_id, session["user_id"]),
        )
        order = cursor.fetchone()
        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for("my_orders"))

        cursor.execute("SELECT phone FROM users WHERE id = %s", (session["user_id"],))
        user_row = cursor.fetchone() or {}
        default_phone = order.get("delivery_phone") or user_row.get("phone") or ""

        cursor.execute(
            """
            SELECT oi.*, p.name AS product_name
            FROM order_items oi
            LEFT JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = %s
        """,
            (order_id,),
        )
        order_items = cursor.fetchall()

        subtotal = Decimal(str(order["total_amount"])) + Decimal(str(order["discount_amount"]))
        return render_template(
            "order_success.html",
            order=order,
            order_items=order_items,
            subtotal=subtotal,
            default_phone=default_phone,
        )
    finally:
        cursor.close()
        db.close()


@app.route("/order/<int:order_id>")
@user_required
def order_details(order_id):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT *
            FROM orders
            WHERE id=%s AND user_id=%s
        """, (order_id, session["user_id"]))
        order = cursor.fetchone()

        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for("my_orders"))

        cursor.execute("""
            SELECT oi.*, p.name, p.image, p.unit
            FROM order_items oi
            JOIN products p ON oi.product_id=p.id
            WHERE oi.order_id=%s
        """, (order_id,))
        items = cursor.fetchall()

        return render_template("order_details.html", order=order, items=items)
    finally:
        cursor.close()
        db.close()


@app.route("/order/<int:order_id>/address", methods=["POST"])
@user_required
def save_order_address(order_id):
    address = request.form.get("delivery_address", "").strip()
    phone = request.form.get("delivery_phone", "").strip()
    next_page = request.form.get("next", "order_success")

    if not address or not phone:
        flash("Please enter both delivery address and phone number.")
        if next_page == "order_details":
            return redirect(url_for("order_details", order_id=order_id))
        return redirect(url_for("order_success", order_id=order_id))

    db = get_db()
    cursor = db.cursor()
    try:
        cursor.execute("""
            UPDATE orders
            SET delivery_address = %s, delivery_phone = %s
            WHERE id = %s AND user_id = %s
        """, (address, phone, order_id, session["user_id"]))
        db.commit()
        flash("Thank you, your address saved.")
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to save delivery details.")
    finally:
        cursor.close()
        db.close()

    if next_page == "order_details":
        return redirect(url_for("order_details", order_id=order_id))
    return redirect(url_for("order_success", order_id=order_id))


@app.route("/admin/add-product", methods=["GET", "POST"])
@admin_required
def add_product():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        if request.method == "POST":
            try:
                name = request.form["name"].strip()
                category_id = request.form.get("category_id") or None
                description = request.form.get("description", "").strip()
                price = Decimal(request.form["price"])
                stock = int(request.form["stock_quantity"])
                unit = request.form.get("unit", "").strip() or "piece"
                image = request.form.get("image", "").strip()

                cursor.execute("""
                    INSERT INTO products
                    (name, category_id, description, price, stock_quantity, unit, image)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """, (name, category_id, description, price, stock, unit, image))

                product_id = cursor.lastrowid

                cursor.execute("""
                    INSERT INTO stock_history
                    (product_id, change_type, quantity, note)
                    VALUES (%s, 'IN', %s, 'Initial stock')
                """, (product_id, stock))

                db.commit()
                flash("Product added successfully.", "success")
                return redirect(url_for("admin_products"))

            except Exception:
                db.rollback()
                flash("Unable to add product.", "danger")

        cursor.execute("SELECT * FROM categories")
        categories = cursor.fetchall()
        return render_template("admin/add_product.html", categories=categories)
    finally:
        cursor.close()
        db.close()


@app.route("/admin/products")
@admin_required
def admin_products():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT p.*, c.category_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            ORDER BY p.id DESC
        """)
        all_products = cursor.fetchall()

        cursor.execute("SELECT id, category_name FROM categories ORDER BY category_name")
        categories = cursor.fetchall()

        edit_id = request.args.get("edit_id", type=int)
        edit_product = None
        if edit_id:
            cursor.execute("SELECT * FROM products WHERE id = %s", (edit_id,))
            edit_product = cursor.fetchone()

        return render_template(
            "admin/products.html",
            products=all_products,
            categories=categories,
            edit_product=edit_product
        )
    finally:
        cursor.close()
        db.close()


@app.route("/admin/edit-product/<int:product_id>", methods=["POST"])
@admin_required
def admin_edit_product(product_id):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("SELECT stock_quantity FROM products WHERE id = %s", (product_id,))
        existing = cursor.fetchone()
        if not existing:
            flash("Product not found.", "danger")
            return redirect(url_for("admin_products"))

        name = request.form["name"].strip()
        category_id = request.form.get("category_id") or None
        price = Decimal(request.form["price"])
        unit = request.form.get("unit", "").strip() or "piece"
        new_stock = int(request.form["stock_quantity"])
        image = request.form.get("image", "").strip()
        description = request.form.get("description", "").strip()

        cursor.execute("""
            UPDATE products
            SET name = %s,
                category_id = %s,
                price = %s,
                unit = %s,
                stock_quantity = %s,
                image = %s,
                description = %s
            WHERE id = %s
        """, (name, category_id, price, unit, new_stock, image, description, product_id))

        diff = new_stock - int(existing["stock_quantity"])
        if diff != 0:
            change_type = "IN" if diff > 0 else "OUT"
            cursor.execute("""
                INSERT INTO stock_history (product_id, change_type, quantity, note)
                VALUES (%s, %s, %s, 'Admin product edit')
            """, (product_id, change_type, abs(diff)))

        db.commit()
        flash("Product and inventory updated successfully.", "success")
    except Exception:
        db.rollback()
        flash("Unable to update product.", "danger")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("admin_products"))


@app.route("/admin/delete-product/<int:product_id>", methods=["POST"])
@admin_required
def admin_delete_product(product_id):
    db = get_db()
    cursor = db.cursor()
    try:
        cursor.execute("DELETE FROM cart WHERE product_id = %s", (product_id,))
        cursor.execute("DELETE FROM stock_history WHERE product_id = %s", (product_id,))
        cursor.execute("DELETE FROM products WHERE id = %s", (product_id,))
        db.commit()
        flash("Product deleted successfully.", "success")
    except mysql.connector.Error:
        db.rollback()
        flash("Cannot delete product because it is linked to existing orders.", "danger")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("admin_products"))


@app.route("/admin/orders")
@admin_required
def admin_orders():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT o.*, u.name AS customer_name
            FROM orders o
            LEFT JOIN users u ON o.user_id = u.id
            ORDER BY o.order_date DESC
        """)
        orders = cursor.fetchall()
        return render_template("admin/orders.html", orders=orders)
    finally:
        cursor.close()
        db.close()


@app.route("/admin/order/<int:order_id>")
@admin_required
def admin_order_details(order_id):
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT o.*, u.name AS customer_name, u.email AS customer_email, u.phone AS account_phone
            FROM orders o
            LEFT JOIN users u ON o.user_id = u.id
            WHERE o.id = %s
        """, (order_id,))
        order = cursor.fetchone()

        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for("admin_orders"))

        cursor.execute("""
            SELECT oi.*, p.name, p.unit
            FROM order_items oi
            LEFT JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = %s
        """, (order_id,))
        items = cursor.fetchall()

        return render_template("admin/order_details.html", order=order, items=items)
    finally:
        cursor.close()
        db.close()


@app.route("/admin/order/<int:order_id>/delete", methods=["POST"])
@admin_required
def admin_delete_order(order_id):
    db = get_db()
    cursor = db.cursor()
    try:
        cursor.execute("DELETE FROM order_items WHERE order_id = %s", (order_id,))
        cursor.execute("DELETE FROM orders WHERE id = %s", (order_id,))
        db.commit()
        flash(f"Order #{order_id} deleted successfully.", "success")
    except mysql.connector.Error:
        db.rollback()
        flash("Unable to delete order.", "danger")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("admin_orders"))


@app.route("/admin/inventory")
@admin_required
def inventory():
    db = get_db()
    cursor = db.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id, name, price, stock_quantity, unit FROM products ORDER BY name")
        products = cursor.fetchall()

        cursor.execute("""
            SELECT sh.*, p.name
            FROM stock_history sh
            JOIN products p ON sh.product_id = p.id
            ORDER BY sh.created_at DESC
            LIMIT 100
        """)
        history = cursor.fetchall()
        return render_template("admin/inventory.html", products=products, history=history)
    finally:
        cursor.close()
        db.close()


@app.route("/admin/update-stock/<int:product_id>", methods=["POST"])
@admin_required
def update_stock(product_id):
    try:
        quantity = Decimal(request.form["quantity"])
        if quantity <= 0:
            raise ValueError()
    except Exception:
        flash("Enter a valid positive quantity.", "danger")
        return redirect(url_for("inventory"))

    db = get_db()
    cursor = db.cursor()
    try:
        cursor.execute("""
            UPDATE products
            SET stock_quantity = stock_quantity + %s
            WHERE id = %s
        """, (quantity, product_id))
        if cursor.rowcount == 0:
            raise ValueError("Product not found.")

        cursor.execute("""
            INSERT INTO stock_history (product_id, change_type, quantity, note)
            VALUES (%s, 'IN', %s, 'Admin stock update')
        """, (product_id, quantity))
        db.commit()
        flash("Stock updated successfully.", "success")
    except Exception:
        db.rollback()
        flash("Unable to update stock.", "danger")
    finally:
        cursor.close()
        db.close()

    return redirect(url_for("inventory"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    debug_enabled = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="127.0.0.1", port=5000, debug=debug_enabled)
    