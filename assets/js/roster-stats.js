/* Roster statistics (shortcode roster-stats): the EN / CN switch. Both sets of tables are in the page. */
(function () {
  "use strict";
  var buttons = document.querySelectorAll("[data-roster-switch]");
  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var server = btn.dataset.rosterSwitch;
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.rosterSwitch === server)); });
      document.querySelectorAll("[data-roster]").forEach(function (box) { box.hidden = box.dataset.roster !== server; });
    });
  });
})();
