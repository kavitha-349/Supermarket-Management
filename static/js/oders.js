document.addEventListener("DOMContentLoaded", function () {
    const searchInput = document.getElementById("orderSearch");
    if (!searchInput) return;

    function filterOrders() {
        const query = searchInput.value.trim().toLowerCase();
        const rows = document.querySelectorAll(".orders-table tbody tr");

        rows.forEach(function (row) {
            const text = row.textContent.toLowerCase();
            const isMatch = !query || text.includes(query);
            row.style.setProperty("display", isMatch ? "table-row" : "none", "important");
        });
    }

    searchInput.addEventListener("input", filterOrders);
    searchInput.addEventListener("keyup", filterOrders);
});