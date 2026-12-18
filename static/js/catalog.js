document.addEventListener("DOMContentLoaded", () => {
    const searchInput = document.getElementById("productSearch");
    const categorySelect = document.getElementById("categoryFilter");
    const priceSelect = document.getElementById("priceFilter");
    const productGrid = document.getElementById("productGrid");

    if (!productGrid) return;

    const cards = Array.from(productGrid.querySelectorAll(".product-card"));

    function filterProducts() {
        const searchTerm = (searchInput ? searchInput.value : "").trim().toLowerCase();
        const selectedCategory = (categorySelect ? categorySelect.value : "").trim().toLowerCase();
        const selectedPrice = priceSelect ? priceSelect.value : "";

        let minPrice = 0;
        let maxPrice = Infinity;

        if (selectedPrice && selectedPrice.includes("-")) {
            const parts = selectedPrice.split("-");
            minPrice = parseFloat(parts[0]) || 0;
            maxPrice = parseFloat(parts[1]) || Infinity;
        }

        cards.forEach((card) => {
            const nameText = (card.querySelector(".product-name")?.textContent || "").toLowerCase();
            const cardCategory = (card.dataset.category || "").trim().toLowerCase();
            const cardPrice = parseFloat(card.dataset.price || "0");

            const matchesSearch = !searchTerm || nameText.includes(searchTerm);
            const matchesCategory = !selectedCategory || cardCategory === selectedCategory;
            const matchesPrice = !selectedPrice || (cardPrice >= minPrice && cardPrice <= maxPrice);

            if (matchesSearch && matchesCategory && matchesPrice) {
                card.style.display = "";
            } else {
                card.style.display = "none";
            }
        });
    }

    if (searchInput) {
        searchInput.addEventListener("input", filterProducts);
    }
    if (categorySelect) {
        categorySelect.addEventListener("change", filterProducts);
    }
    if (priceSelect) {
        priceSelect.addEventListener("change", filterProducts);
    }
});