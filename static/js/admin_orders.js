document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("adminOrderSearch");
    const rows = document.querySelectorAll(".order-row");

    if (searchInput && rows.length > 0) {
        searchInput.addEventListener("input", () => {
            const term = searchInput.value.trim().toLowerCase();
            rows.forEach((row) => {
                const idText = row.querySelector(".col-id")?.textContent.toLowerCase() || "";
                const userText = row.querySelector(".col-user")?.textContent.toLowerCase() || "";
                const statusText = row.querySelector(".col-status")?.textContent.toLowerCase() || "";
                const match = idText.includes(term) || userText.includes(term) || statusText.includes(term);
                row.style.display = match ? "" : "none";
            });
        });
    }
});