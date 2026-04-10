(function () {
  const ASSISTANT_BRAND = "Legal Knowledge Graph Assistant";

  function replaceBrandingText() {
    const candidates = document.querySelectorAll("h1, h2, h3, h4, span, div, p");

    for (const node of candidates) {
      const raw = (node && node.textContent ? node.textContent : "").trim();
      if (raw !== "Chainlit") {
        continue;
      }

      node.textContent = ASSISTANT_BRAND;
    }

    if (document && document.title) {
      document.title = document.title.replace(/Chainlit/g, ASSISTANT_BRAND);
    }
  }

  function initBrandingObserver() {
    replaceBrandingText();

    const observer = new MutationObserver(() => {
      replaceBrandingText();
    });

    observer.observe(document.body, {
      childList: true,
      subtree: true,
    });
  }

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", initBrandingObserver);
  } else {
    initBrandingObserver();
  }
})();
