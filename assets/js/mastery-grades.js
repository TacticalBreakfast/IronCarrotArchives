/*
 * Mastery grade list (shortcode mastery-grades): column sorting and the rarity
 * and primary/secondary filters.
 */
(function () {
  "use strict";
  document.querySelectorAll("[data-grades]").forEach(function (box) {
    var body = box.querySelector("tbody");
    var original = Array.prototype.slice.call(body.rows);
    var count = box.querySelector("[data-grades-count]");
    var rarityBtns = Array.prototype.slice.call(box.querySelectorAll("[data-grades-rarity]"));
    var skillBtns = Array.prototype.slice.call(box.querySelectorAll("[data-grades-skills]"));

    function pressed(btn) { return btn.getAttribute("aria-pressed") === "true"; }

    function filter() {
      var rarities = rarityBtns.filter(pressed).map(function (b) { return b.dataset.gradesRarity; });
      var skills = skillBtns.filter(pressed)[0].dataset.gradesSkills;
      var shown = 0;
      original.forEach(function (row) {
        var ok = rarities.indexOf(row.dataset.rarity) >= 0 && (skills === "all" || row.dataset.skills === skills);
        row.hidden = !ok;
        if (ok) shown++;
      });
      count.textContent = (shown === original.length ? "" : shown + " of ") + original.length + " skills";
    }
    rarityBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        btn.setAttribute("aria-pressed", String(!pressed(btn)));
        filter();
      });
    });
    skillBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        skillBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(b === btn)); });
        filter();
      });
    });

    function value(row, kind, col) {
      if (kind === "rarity") return +row.dataset.rarity;
      if (kind === "grade") return +row.cells[col].dataset.rank;
      return row.cells[col].textContent.trim();
    }
    box.querySelectorAll("[data-grades-sort]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var kind = btn.dataset.gradesSort, th = btn.closest("th"), was = th.getAttribute("aria-sort");
        // First click: names and skills A-Z, everything else best (or Y) first. Then it flips.
        var dir = was ? (was === "ascending" ? -1 : 1) : (kind === "name" || kind === "skill" ? 1 : -1);
        var keyed = original.map(function (row) { return { row: row, v: value(row, kind, th.cellIndex) }; });
        keyed.sort(function (a, b) {
          if (kind === "name" || kind === "skill" || kind === "note") return dir * a.v.localeCompare(b.v, "en");
          // None and -- stay at the end both ways.
          if (kind === "grade" && (a.v <= 0 || b.v <= 0)) return b.v - a.v;
          return dir * (a.v - b.v);
        });
        keyed.forEach(function (k) { body.appendChild(k.row); });
        box.querySelectorAll("th[aria-sort]").forEach(function (h) { h.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
      });
    });
  });
})();
