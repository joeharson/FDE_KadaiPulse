/* Shared v1.3 UI helpers: theme toggle (light default + prefers-color-scheme),
 * animated counters (disabled under prefers-reduced-motion), and toast helper.
 * Zero external dependencies.
 */
(function () {
  "use strict";

  const THEME_KEY = "cc_theme";

  function reducedMotion() {
    try {
      return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch {
      return false;
    }
  }

  function getSavedTheme() {
    try {
      const t = localStorage.getItem(THEME_KEY);
      return t === "dark" || t === "light" ? t : null;
    } catch {
      return null;
    }
  }

  function resolveTheme() {
    const saved = getSavedTheme();
    if (saved) return saved;
    try {
      if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
        return "dark";
      }
    } catch {}
    return "light";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      const isDark = theme === "dark";
      btn.setAttribute("aria-label", isDark ? "Switch to light theme" : "Switch to dark theme");
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
      btn.textContent = isDark ? "Light" : "Dark";
    });
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {}
    applyTheme(next);
  }

  function animateCounter(el, targetValue, formatter) {
    if (!el) return;
    const target = Number(targetValue || 0);
    const fmt = formatter || ((v) => Math.round(v).toLocaleString("en-IN"));
    if (reducedMotion() || !Number.isFinite(target) || target === 0) {
      el.textContent = fmt(target);
      return;
    }
    const start = performance.now();
    const dur = 320;
    function step(now) {
      const t = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = fmt(target * eased);
      if (t < 1) requestAnimationFrame(step);
      else el.textContent = fmt(target);
    }
    requestAnimationFrame(step);
  }

  function initTheme() {
    applyTheme(resolveTheme());
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", toggleTheme);
    });
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const onChange = (e) => {
        if (!getSavedTheme()) applyTheme(e.matches ? "dark" : "light");
      };
      if (mq.addEventListener) mq.addEventListener("change", onChange);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTheme);
  } else {
    initTheme();
  }

  window.CC_UI = {
    applyTheme,
    toggleTheme,
    resolveTheme,
    animateCounter,
    reducedMotion,
  };
})();
