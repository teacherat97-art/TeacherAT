document.addEventListener("DOMContentLoaded", () => {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const header = document.querySelector(".topbar");
  const nav = document.querySelector(".nav");
  const toggle = document.querySelector(".nav-toggle");

  const updateHeader = () => {
    if (header) header.classList.toggle("is-scrolled", window.scrollY > 12);
  };
  updateHeader();
  window.addEventListener("scroll", updateHeader, { passive: true });

  if (toggle && nav) {
    toggle.addEventListener("click", () => {
      const open = !nav.classList.contains("is-open");
      nav.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", String(open));
    });

    nav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        if (window.innerWidth <= 900) {
          nav.classList.remove("is-open");
          toggle.setAttribute("aria-expanded", "false");
        }
      });
    });
  }

  const currentPath = window.location.pathname.replace(/\/+$/, "") || "/";
  document.querySelectorAll(".nav a").forEach((link) => {
    try {
      const linkPath = new URL(link.href, window.location.origin).pathname.replace(/\/+$/, "") || "/";
      if (linkPath === currentPath || (linkPath !== "/" && currentPath.startsWith(linkPath + "/"))) {
        link.classList.add("active");
      }
    } catch (_) {}
  });

  if (!reducedMotion && "IntersectionObserver" in window) {
    const revealTargets = document.querySelectorAll(
      ".section > .panel, .section > .cards, .ta-section > *, .ta-final"
    );
    const observer = new IntersectionObserver((entries, obs) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          obs.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08, rootMargin: "0px 0px -24px 0px" });

    revealTargets.forEach((el) => {
      el.classList.add("scroll-reveal");
      observer.observe(el);
    });
  }

  if (!reducedMotion) {
    document.querySelectorAll(".magnetic").forEach((card) => {
      card.addEventListener("mousemove", (e) => {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left - rect.width / 2;
        const y = e.clientY - rect.top - rect.height / 2;
        card.style.transform = `translateY(-6px) rotateX(${(-y / 45).toFixed(2)}deg) rotateY(${(x / 45).toFixed(2)}deg)`;
      });
      card.addEventListener("mouseleave", () => {
        card.style.transform = "";
      });
    });
  }
});
/* Global English TTS for educational content. Uses DOM data attributes instead
   of interpolated inline JavaScript, so apostrophes such as What's / I'm are safe. */
window.teacherATSpeak = function teacherATSpeak(text, options = {}) {
  const value = String(text || "").trim();
  if (!value || !/[A-Za-z]/.test(value)) return false;
  if (!("speechSynthesis" in window)) return false;
  const utterance = new SpeechSynthesisUtterance(value);
  utterance.lang = options.lang || "en-US";
  utterance.rate = Number(options.rate || 0.82);
  utterance.pitch = Number(options.pitch || 1);
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
  return true;
};

document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-speak-en]");
  if (!target) return;
  const text = target.dataset.speakEn || target.textContent || "";
  if (!/[A-Za-z]/.test(text)) return;
  // Radio labels remain selectable while their text can also be pronounced.
  window.teacherATSpeak(text);
});
