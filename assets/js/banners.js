/*
 * Banner page (shortcode banners): keeps the sections right between rebuilds.
 * The site is rebuilt when new game data arrives, not when a banner starts or
 * ends, so each card is re-sorted here from its EN times.
 */
(function () {
  "use strict";
  var lists = {};
  document.querySelectorAll("[data-ban-list]").forEach(function (l) { lists[l.dataset.banList] = l; });

  function update() {
    var now = Date.now();
    document.querySelectorAll("[data-ban-start]").forEach(function (card) {
      if (Date.parse(card.dataset.banEnd) <= now) { card.remove(); return; }
      var live = Date.parse(card.dataset.banStart) <= now;
      if (!live || !lists.now || card.parentElement === lists.now) return;
      // Same order as the template: by start day, then pool.
      var after = Array.prototype.find.call(lists.now.querySelectorAll("[data-ban-order]"), function (c) {
        return c.dataset.banOrder > card.dataset.banOrder;
      });
      lists.now.insertBefore(card, after || lists.now.querySelector(".ban-list__empty"));
    });
    Object.keys(lists).forEach(function (k) {
      lists[k].querySelector(".ban-list__empty").hidden = !!lists[k].querySelector("[data-ban-start]");
    });
    document.querySelectorAll("[data-ban-next]").forEach(function (box) {
      var overdue = Date.parse(box.dataset.banNext) <= now;
      box.querySelector("[data-ban-when]").hidden = overdue;
      box.querySelector("[data-ban-overdue]").hidden = !overdue;
    });
  }

  update();
  // For a tab left open.
  setInterval(update, 60000);
})();
