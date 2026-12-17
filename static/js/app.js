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

  // Footer Email Contact Form (AJAX like EduAI contact_page)
  const footerForm = document.querySelector("[data-footer-contact-form]");
  const footerStatus = document.querySelector("[data-footer-contact-status]");
  if (footerForm && footerStatus) {
    footerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const submitBtn = footerForm.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.disabled = true;
      footerStatus.hidden = true;
      try {
        const resp = await fetch(footerForm.action, {
          method: "POST",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            Accept: "application/json",
          },
          body: new FormData(footerForm),
        });
        const data = await resp.json();
        footerStatus.hidden = false;
        if (resp.ok && data.success) {
          footerStatus.className = "footer-form-status is-success";
          footerStatus.textContent = data.message || "Message sent.";
          footerForm.reset();
        } else {
          footerStatus.className = "footer-form-status is-error";
          footerStatus.textContent = data.error || "Could not send message.";
        }
      } catch {
        footerForm.submit();
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }
});
