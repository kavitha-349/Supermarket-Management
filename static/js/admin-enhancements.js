
/* FreshMart Admin - page-aware enhancements (no backend changes) */
document.addEventListener("DOMContentLoaded", () => {
  const $ = (s, root=document) => root.querySelector(s);
  const $$ = (s, root=document) => [...root.querySelectorAll(s)];

  // Smart table search for the existing inventory and order search boxes.
  const searchConfigs = [
    { id:"stockSearch", rows:"#stockTableBody tr", empty:"No matching products found." },
    { id:"adminOrderSearch", rows:".orders-table tbody tr, table tbody tr.order-row", empty:"No matching orders found." }
  ];
  searchConfigs.forEach(cfg => {
    const input = document.getElementById(cfg.id);
    if (!input) return;
    const rows = $$(cfg.rows);
    let empty = input.parentElement.querySelector(".fm-empty-search");
    if (!empty) {
      empty = document.createElement("p");
      empty.className = "fm-empty-search";
      empty.textContent = cfg.empty;
      empty.hidden = true;
      input.parentElement.appendChild(empty);
    }
    const filter = () => {
      const term = input.value.trim().toLocaleLowerCase();
      let visible = 0;
      rows.forEach(row => {
        const match = row.textContent.toLocaleLowerCase().includes(term);
        row.classList.toggle("fm-hidden-row", !match);
        if (match) visible++;
      });
      empty.hidden = visible !== 0;
    };
    input.addEventListener("input", filter);
    filter();
  });

  // Add show/hide controls to password fields without changing form names.
  $$('input[type="password"]').forEach(input => {
    const wrap = document.createElement("div");
    wrap.className = "fm-password-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "fm-password-toggle";
    toggle.textContent = "Show";
    toggle.setAttribute("aria-label", "Show password");
    toggle.addEventListener("click", () => {
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      toggle.textContent = visible ? "Hide" : "Show";
      toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
    });
    wrap.appendChild(toggle);
  });

  // Prevent accidental double-click submission; normal Flask POST remains unchanged.
  $$('form').forEach(form => {
    form.addEventListener("submit", event => {
      if (!form.checkValidity()) return;
      const submit = form.querySelector('button[type="submit"],input[type="submit"]');
      if (!submit || submit.dataset.allowRepeat === "true") return;
      if (submit.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      submit.dataset.submitting = "true";
      if (submit.tagName === "BUTTON") {
        submit.dataset.originalText = submit.textContent;
        submit.textContent = "Please wait…";
      }
      submit.style.opacity = ".75";
    });
  });

  // Confirm destructive actions only where an explicit confirmation message exists.
  $$('form[onsubmit*="confirm"]').forEach(form => {
    form.addEventListener("submit", event => {
      if (form.dataset.fmConfirmed === "true") return;
      const button = form.querySelector('button[type="submit"]');
      const label = button ? button.textContent.trim() : "this action";
      if (!window.confirm(`Are you sure you want to ${label.toLowerCase()}?`)) {
        event.preventDefault();
      } else {
        form.dataset.fmConfirmed = "true";
      }
    }, true);
  });

  // Quick search shortcut: Ctrl/Cmd + K.
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      const search = $("#stockSearch") || $("#adminOrderSearch") || $('input[type="search"]');
      if (search) {
        event.preventDefault();
        search.focus();
        search.select();
      }
    }
  });

  // Helpful live character counter for longer notes/descriptions.
  $$("textarea[maxlength]").forEach(area => {
    const counter = document.createElement("small");
    counter.className = "fm-char-count";
    counter.style.cssText = "display:block;text-align:right;color:#525252;margin-top:4px";
    area.insertAdjacentElement("afterend", counter);
    const update = () => counter.textContent = `${area.value.length}/${area.maxLength} characters`;
    area.addEventListener("input", update);
    update();
  });

  // Subtle page-specific welcome label and current time for admin pages.
  const header = $(".admin-brand") || $(".admin-header h2") || $(".topbar strong");
  if (header && !$(".fm-admin-tagline")) {
    const note = document.createElement("small");
    note.className = "fm-admin-tagline";
    note.textContent = " • Admin Workspace";
    note.style.cssText = "font-size:11px;font-weight:600;color:#737373;letter-spacing:.02em";
    header.appendChild(note);
  }
});
