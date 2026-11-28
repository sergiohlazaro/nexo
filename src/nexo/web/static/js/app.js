// NEXO front-end behaviour. No inline scripts or eval: compatible with a strict CSP.
// Alpine components are registered here (Alpine CSP build) before Alpine starts.
(function () {
  "use strict";

  document.addEventListener("alpine:init", function () {
    // Application shell: mobile sidebar.
    window.Alpine.data("shell", function () {
      return {
        open: false,
        get shellClass() {
          return { "is-open": this.open };
        },
        toggle() {
          this.open = !this.open;
        },
        close() {
          this.open = false;
        },
      };
    });

    // Upload area: drag & drop or file picker, submits the form.
    window.Alpine.data("dropzone", function () {
      return {
        over: false,
        get zoneClass() {
          return { "dropzone--over": this.over };
        },
        enter() {
          this.over = true;
        },
        leave() {
          this.over = false;
        },
        drop(event) {
          this.over = false;
          var files = event.dataTransfer && event.dataTransfer.files;
          if (!files || !files.length) return;
          this.$refs.input.files = files;
          this.submit();
        },
        submit() {
          if (this.$refs.input.files.length) this.$root.requestSubmit();
        },
      };
    });
  });

  function effectiveTheme() {
    var current = document.documentElement.getAttribute("data-theme");
    if (current === "light" || current === "dark") return current;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  document.addEventListener("click", function (event) {
    var toggle = event.target.closest("[data-theme-toggle]");
    if (!toggle) return;
    var next = effectiveTheme() === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      window.localStorage.setItem("nexo-theme", next);
    } catch (e) {
      /* not persisted */
    }
  });

  // Collapsible sidebar groups, remembered per browser. The group holding the current
  // page always stays open.
  var NAV_KEY = "nexo-nav-collapsed";
  function collapsedGroups() {
    try {
      return JSON.parse(window.localStorage.getItem(NAV_KEY) || "[]");
    } catch (e) {
      return [];
    }
  }
  function setCollapsed(section, collapsed) {
    section.classList.toggle("is-collapsed", collapsed);
    var button = section.querySelector("[data-nav-toggle]");
    if (button) button.setAttribute("aria-expanded", collapsed ? "false" : "true");
  }
  document.addEventListener("DOMContentLoaded", function () {
    var stored = collapsedGroups();
    document.querySelectorAll("[data-nav-section]").forEach(function (section) {
      var key = section.getAttribute("data-nav-section");
      if (stored.indexOf(key) !== -1 && !section.querySelector(".is-active")) {
        setCollapsed(section, true);
      }
    });
  });
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-nav-toggle]");
    if (!button) return;
    var section = button.closest("[data-nav-section]");
    var collapsed = !section.classList.contains("is-collapsed");
    setCollapsed(section, collapsed);
    var key = section.getAttribute("data-nav-section");
    var stored = collapsedGroups().filter(function (k) {
      return k !== key;
    });
    if (collapsed) stored.push(key);
    try {
      window.localStorage.setItem(NAV_KEY, JSON.stringify(stored));
    } catch (e) {
      /* not persisted */
    }
  });

  // Confirmation for destructive forms: <form data-confirm="¿Seguro?">.
  document.addEventListener("submit", function (event) {
    var message = event.target.getAttribute("data-confirm");
    if (message && !window.confirm(message)) event.preventDefault();
  });

  // Long-running forms (assistant): <form data-busy="Texto"> shows progress and
  // prevents double submission.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    var text = form.getAttribute("data-busy");
    if (!text || event.defaultPrevented) return;
    var button = form.querySelector("button[type=submit]");
    var status = form.querySelector("[data-busy-text]");
    if (button) {
      button.disabled = true;
      button.classList.add("is-busy");
    }
    if (status) status.textContent = text;
  });

  // Composer: Enter sends, Shift+Enter adds a new line.
  document.addEventListener("keydown", function (event) {
    var el = event.target;
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    if (!el.matches(".composer textarea")) return;
    event.preventDefault();
    if (el.value.trim()) el.form.requestSubmit();
  });

  // Auto-submit selects marked with data-autosubmit (workspace selector, filters).
  // data-autosubmit="required" only submits when a value is chosen.
  document.addEventListener("change", function (event) {
    var el = event.target;
    if (!el.matches("select[data-autosubmit]")) return;
    if (el.getAttribute("data-autosubmit") === "required" && !el.value) return;
    el.form.requestSubmit();
  });
})();
