/*
 * M3 rates (shortcode m3-rates): column sorting, the rarity and new
 * operator / new module filters, and the switch between shares of owners and shares of E2 owners (numbers and colours).
 */
(function () {
  "use strict";
  document.querySelectorAll("[data-m3]").forEach(function (box) {
    var body = box.querySelector("tbody");
    var original = Array.prototype.slice.call(body.rows);
    var count = box.querySelector("[data-m3-count]");
    var rarityBtns = Array.prototype.slice.call(box.querySelectorAll("[data-m3-rarity]"));
    var newBtns = Array.prototype.slice.call(box.querySelectorAll("[data-m3-new]"));
    var ofBtns = Array.prototype.slice.call(box.querySelectorAll("[data-m3-of]"));

    function pressed(btn) { return btn.getAttribute("aria-pressed") === "true"; }

    function filter() {
      var rarities = rarityBtns.filter(pressed).map(function (b) { return b.dataset.m3Rarity; });
      var only = newBtns.filter(pressed)[0].dataset.m3New;
      var shown = 0;
      original.forEach(function (row) {
        row.hidden = rarities.indexOf(row.dataset.rarity) < 0 ||
          (only !== "" && row.dataset.new.split(" ").indexOf(only) < 0);
        if (!row.hidden) shown++;
      });
      count.textContent = (shown === original.length ? "" : shown + " of ") + original.length + " operators";
    }
    rarityBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        btn.setAttribute("aria-pressed", String(!pressed(btn)));
        filter();
      });
    });
    newBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        newBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(b === btn)); });
        filter();
      });
    });

    // The value a cell sorts by; null (nothing there) stays at the end both ways.
    function value(row, kind, col) {
      var cell = row.cells[col], text = cell.textContent.trim();
      if (kind === "rarity") return +row.dataset.rarity;
      if (kind === "date") return cell.dataset.v || null;
      if (kind === "name") return text;
      var n = parseFloat(text.replace(/[~,]/g, ""));
      return isNaN(n) ? null : n;
    }
    function sort(th) {
      var kind = th.querySelector("button").dataset.m3Sort;
      var dir = th.getAttribute("aria-sort") === "ascending" ? 1 : -1;
      var keyed = original.map(function (row) { return { row: row, v: value(row, kind, th.cellIndex) }; });
      keyed.sort(function (a, b) {
        if (a.v === null || b.v === null) return (a.v === null) - (b.v === null);
        if (kind === "name") return dir * a.v.localeCompare(b.v, "en");
        return dir * (a.v < b.v ? -1 : a.v > b.v ? 1 : 0);
      });
      keyed.forEach(function (k) { body.appendChild(k.row); });
    }
    box.querySelectorAll("[data-m3-sort]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var th = btn.closest("th"), was = th.getAttribute("aria-sort");
        // First click: names A-Z, everything else highest or latest first. Then it flips.
        var up = was ? was !== "ascending" : btn.dataset.m3Sort === "name";
        box.querySelectorAll("th[aria-sort]").forEach(function (h) { h.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", up ? "ascending" : "descending");
        sort(th);
      });
    });

    ofBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        ofBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(b === btn)); });
        body.querySelectorAll("[data-own]").forEach(function (cell) {
          cell.textContent = cell.dataset[btn.dataset.m3Of];
          var colour = cell.dataset[btn.dataset.m3Of + "Hl"];
          cell.className = "eff-num" + (colour ? " " + colour : "");
        });
        sort(box.querySelector("th[aria-sort]"));
      });
    });
  });
})();
