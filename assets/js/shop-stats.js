/*
 * Gold shop statistics (shortcode shop-stats): keeps the days since, "Now" and
 * "Upcoming" right between rebuilds, with the same rules as the shortcode. The
 * starting row order needs no update: it only changes when new banners are
 * loaded. Also sorts a table when one of its column headings is clicked.
 */
(function () {
  "use strict";
  function update() {
    var now = Date.now();
    document.querySelectorAll("[data-shop-end]").forEach(function (row) {
      var end = Date.parse(row.dataset.shopEnd);
      var date = row.querySelector("[data-shop-date]");
      var days = row.querySelector("[data-shop-days]");
      if (end <= now) {
        date.textContent = date.dataset.shopDate;
        days.textContent = Math.floor((now - end) / 86400000);
      } else {
        date.textContent = Date.parse(row.dataset.shopStart) > now ? "Upcoming" : "Now";
        days.textContent = "–";
      }
    });
    document.querySelectorAll("[data-shop-released]").forEach(function (cell) {
      cell.textContent = Math.floor((now - Date.parse(cell.dataset.shopReleased)) / 86400000);
    });
  }
  /* Sorting. Each value is a string (names) or a number; null = no run yet,
     which stays at the bottom in both directions. */
  function sortValue(row, kind, col) {
    if (kind === "name") return row.cells[col].textContent.trim();
    if (kind === "number" || kind === "position") return +row.cells[col].textContent;
    // The end time, so "Now" and "Upcoming" sort too. A later end = fewer days since.
    if (!row.dataset.shopEnd) return null;
    return Date.parse(row.dataset.shopEnd) * (kind === "days" ? -1 : 1);
  }

  document.querySelectorAll(".shop-table").forEach(function (table) {
    var body = table.tBodies[0];
    var original = Array.prototype.slice.call(body.rows);
    table.querySelectorAll("[data-shop-sort]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var kind = btn.dataset.shopSort, th = btn.closest("th"), was = th.getAttribute("aria-sort");
        // First click: names A-Z, positions from 1, everything else highest or latest first. Then it flips.
        var dir = was ? (was === "ascending" ? -1 : 1) : (kind === "name" || kind === "position" ? 1 : -1);
        var keyed = original.map(function (row) { return { row: row, v: sortValue(row, kind, th.cellIndex) }; });
        keyed.sort(function (a, b) {
          if (a.v === null || b.v === null) return (a.v === null) - (b.v === null);
          return dir * (kind === "name" ? a.v.localeCompare(b.v, "en") : a.v - b.v);
        });
        keyed.forEach(function (k) { body.appendChild(k.row); });
        table.querySelectorAll("th[aria-sort]").forEach(function (h) { h.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
      });
    });
  });

  update();
  // For a tab left open.
  setInterval(update, 60000);
})();
