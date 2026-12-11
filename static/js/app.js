document.addEventListener("DOMContentLoaded", () => {
  const nav = document.querySelector(".site-nav");
  if (nav) {
    window.addEventListener("scroll", () => {
      nav.classList.toggle("scrolled", window.scrollY > 8);
    });
  }

  const toggle = document.querySelector("[data-nav-toggle]");
  const links = document.querySelector("[data-nav-links]");
  if (toggle && links) {
    toggle.addEventListener("click", () => {
      links.classList.toggle("open");
    });
  }

  const wsToggle = document.querySelector("[data-workspace-toggle]");
  const wsDrawer = document.querySelector("[data-workspace-drawer]");
  if (wsToggle && wsDrawer) {
    wsToggle.addEventListener("click", () => {
      const isOpen = wsDrawer.classList.toggle("open");
      wsToggle.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // Oura Silver-Stage Pill-Tab Division Switcher
  const tabButtons = document.querySelectorAll("[data-division-tab]");
  const tabPanels = document.querySelectorAll("[data-division-panel]");
  if (tabButtons.length && tabPanels.length) {
    tabButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-division-tab");
        tabButtons.forEach((b) => b.classList.remove("active"));
        tabPanels.forEach((p) => {
          p.hidden = p.getAttribute("data-division-panel") !== target;
        });
        btn.classList.add("active");
      });
    });
  }
});
