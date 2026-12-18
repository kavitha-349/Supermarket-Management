document.addEventListener("DOMContentLoaded", () => {
    const cards = document.querySelectorAll(".stat-box, .status-card");
    cards.forEach((el) => {
        el.addEventListener("mouseenter", () => {
            el.style.borderColor = "#111111";
        });
        el.addEventListener("mouseleave", () => {
            el.style.borderColor = "#e2e4e7";
        });
    });
});