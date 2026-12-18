document.addEventListener("DOMContentLoaded", () => {
    const authForms = document.querySelectorAll("#registerForm, #loginForm");

    authForms.forEach((form) => {
        form.addEventListener("submit", () => {
            const btn = form.querySelector("button[type='submit']");
            if (btn) {
                btn.disabled = true;
                setTimeout(() => {
                    btn.disabled = false;
                }, 1500);
            }
        });
    });
});
document.querySelectorAll(".password-toggle-btn").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const input = document.getElementById(btn.getAttribute("data-target"));
                if (!input) return;
                const isHidden = input.type === "password";
                input.type = isHidden ? "text" : "password";
                btn.textContent = isHidden ? "🙈" : "👁️";
                btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
            });
        });