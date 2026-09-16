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
  const preferredLanguage = options.lang || "en-US";
  utterance.lang = preferredLanguage;
  utterance.rate = Number(options.rate ?? 0.85);
  utterance.pitch = Number(options.pitch ?? 1);
  utterance.volume = Number(options.volume ?? 1);

  const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
  const candidate = voices.find((voice) => new RegExp(`^${preferredLanguage.replace('-', '')}.*`, "i").test(voice.lang))
    || voices.find((voice) => /^en[-_]/i.test(voice.lang))
    || voices.find((voice) => /en-US|en-GB|en-AU|en-CA/i.test(voice.lang))
    || voices[0]
    || null;

  if (candidate) utterance.voice = candidate;

  if (window.speechSynthesis.speaking || window.speechSynthesis.pending) {
    window.speechSynthesis.cancel();
  }
  window.speechSynthesis.speak(utterance);
  return true;
};

function attachEnglishSpeechButtons() {
  document.querySelectorAll("[data-speak], [data-speak-en]").forEach((node) => {
    if (node.dataset.ttsBound === "true") return;
    const text = String(node.dataset.speak || node.dataset.speakEn || node.textContent || "").trim();
    if (!text || !/[A-Za-z]/.test(text)) return;

    const existingButton = node.querySelector(".tts-btn");
    if (existingButton) {
      node.dataset.ttsBound = "true";
      return;
    }

    const button = document.createElement("button");
    button.type = "button";
    button.className = "tts-btn";
    button.setAttribute("aria-label", "استمع إلى النص الإنجليزي");
    button.title = "استمع إلى النص الإنجليزي";
    button.innerHTML = "🔊";
    button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      window.teacherATSpeak(text, { rate: 0.85 });
    });

    node.dataset.ttsBound = "true";
    if (node.tagName === "BUTTON" || node.tagName === "A" || node.tagName === "INPUT") {
      node.insertAdjacentElement("afterend", button);
    } else {
      node.appendChild(button);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  attachEnglishSpeechButtons();

  if ("speechSynthesis" in window && window.speechSynthesis.onvoiceschanged !== undefined) {
    window.speechSynthesis.onvoiceschanged = () => {
      attachEnglishSpeechButtons();
    };
  }
});

document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-speak-en]");
  if (!target) return;
  const text = target.dataset.speakEn || target.textContent || "";
  if (!/[A-Za-z]/.test(text)) return;
  window.teacherATSpeak(text, { rate: 0.85 });
});

document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-speak]");
  if (!target || target.querySelector(".tts-btn") === event.target) return;
  if (target.dataset.ttsBound !== "true") return;
  const text = target.dataset.speak || target.textContent || "";
  if (!/[A-Za-z]/.test(text)) return;
  window.teacherATSpeak(text, { rate: 0.85 });
});

function setupTeacherATEnhancements() {
  const root = document.querySelector("[data-teacher-at]");
  if (!root) return;

  const radios = Array.from(root.querySelectorAll("[data-ta-edition]"));
  const labels = Array.from(root.querySelectorAll("[data-ta-edition-label]"));
  const heroDownload = root.querySelector("[data-ta-hero-download]");
  const manifestDownload = root.querySelector("[data-ta-manifest-download]");
  const whatsappLink = root.querySelector("[data-ta-whatsapp]");

  const updateEdition = (audience) => {
    root.dataset.selectedAudience = audience;
    labels.forEach((label) => {
      const input = label.querySelector("[data-ta-edition]");
      label.classList.toggle("is-selected", input && input.value === audience);
    });

    root.querySelectorAll("[data-ta-value]").forEach((element) => {
      const value = element.getAttribute(`data-${audience}-value`);
      if (value !== null) element.textContent = value;
    });

    const audienceUrl = (element, name = "url") => element && element.getAttribute(`data-${audience}-${name}`);
    const heroUrl = audienceUrl(heroDownload);
    const manifestUrl = audienceUrl(manifestDownload);
    if (heroDownload && heroUrl) heroDownload.href = heroUrl;
    if (manifestDownload && manifestUrl) manifestDownload.href = manifestUrl;
    if (whatsappLink) {
      const whatsappUrl = audienceUrl(whatsappLink, "whatsapp");
      if (whatsappUrl) whatsappLink.href = whatsappUrl;
    }
    if (heroDownload) heroDownload.textContent = audience === "teacher" ? "تحميل نسخة الأستاذ" : "تحميل نسخة التلميذ";
  };

  radios.forEach((radio) => {
    radio.addEventListener("change", () => updateEdition(radio.value));
  });
  const initial = radios.find((radio) => radio.checked) || radios[0];
  if (initial) updateEdition(initial.value);

  const copyButton = root.querySelector("[data-copy-rip]");
  const copyStatus = root.querySelector("#ta-copy-status");
  if (copyButton && copyStatus) {
    copyButton.addEventListener("click", async () => {
      const value = copyButton.getAttribute("data-copy-rip") || "";
      if (!value) return;
      copyButton.disabled = true;
      try {
        if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") throw new Error("Clipboard unavailable");
        await navigator.clipboard.writeText(value);
        copyStatus.textContent = "تم نسخ RIP.";
      } catch (_) {
        copyStatus.textContent = "تعذر النسخ تلقائيًا؛ حدّد رقم RIP وانسخه يدويًا.";
      } finally {
        copyButton.disabled = false;
      }
    });
  }
}

document.addEventListener("DOMContentLoaded", setupTeacherATEnhancements);
