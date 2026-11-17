/* Лёгкие улучшения поверх Material: подсветка блока «чего не хватает». */
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".blockers").forEach(function (el) {
    el.setAttribute("data-label", "Узкие места");
  });
});