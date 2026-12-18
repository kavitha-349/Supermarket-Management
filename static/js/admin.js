document.addEventListener("DOMContentLoaded", () => {
    const stockSearch = document.getElementById("stockSearch");
    const stockRows = document.querySelectorAll(".stock-row");

    if (stockSearch && stockRows.length > 0) {
        stockSearch.addEventListener("input", () => {
            const query = stockSearch.value.trim().toLowerCase();
            stockRows.forEach((row) => {
                const nameEl = row.querySelector(".item-name");
                const nameText = nameEl ? nameEl.textContent.toLowerCase() : "";
                row.style.display = nameText.includes(query) ? "" : "none";
            });
        });
    }

    const forms = document.querySelectorAll("form");
    forms.forEach((form) => {
        form.addEventListener("submit", () => {
            const submitBtn = form.querySelector("button[type='submit']");
            if (submitBtn) {
                submitBtn.disabled = true;
                setTimeout(() => {
                    submitBtn.disabled = false;
                }, 1500);
            }
        });
    });
});