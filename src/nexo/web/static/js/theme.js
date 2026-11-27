// Applies the saved theme before first paint (loaded synchronously in <head>).
(function () {
  "use strict";
  var theme = "system";
  try {
    theme = window.localStorage.getItem("nexo-theme") || "system";
  } catch (e) {
    /* storage unavailable: follow the system */
  }
  if (theme !== "light" && theme !== "dark") theme = "system";
  document.documentElement.setAttribute("data-theme", theme);
})();
