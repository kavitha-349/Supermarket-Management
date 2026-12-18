document.addEventListener("DOMContentLoaded", () => {
    const checkoutData = document.getElementById("checkoutData");
    if (!checkoutData) return;

    const subtotal = Number(checkoutData.dataset.subtotal || 0);
    const offerInputs = document.querySelectorAll('input[name="offer_id"]');
    const discountPreview = document.getElementById("discountPreview");
    const finalPreview = document.getElementById("finalPreview");
    const offerMessage = document.getElementById("offerMessage");

    function updateOfferPreview() {
        const selected = document.querySelector('input[name="offer_id"]:checked');
        let percentage = 0;

        if (offerMessage) offerMessage.textContent = "";

        if (selected && selected.value !== "") {
            const minPurchase = Number(selected.dataset.minPurchase || 0);
            const offerDiscount = Number(selected.dataset.discount || 0);

            if (subtotal >= minPurchase) {
                percentage = offerDiscount;
            } else if (offerMessage) {
                offerMessage.textContent =
                    "Minimum purchase of ₹" + minPurchase.toFixed(2) + " required. No discount applied.";
            }
        }

        const discount = (subtotal * percentage) / 100;
        const finalAmount = Math.max(0, subtotal - discount);

        if (discountPreview) discountPreview.textContent = "₹" + discount.toFixed(2);
        if (finalPreview) finalPreview.textContent = "₹" + finalAmount.toFixed(2);
    }

    offerInputs.forEach((input) => {
        input.addEventListener("change", updateOfferPreview);
    });

    updateOfferPreview();
});