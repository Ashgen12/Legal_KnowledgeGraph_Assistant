(function () {
  const ASSISTANT_BRAND = "Legal Knowledge Graph Assistant";
  const MIC_BUTTON_ID = "lkga-browser-mic";
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  let recognition = null;
  let listening = false;
  let finalTranscript = "";

  function replaceBrandingText() {
    const candidates = document.querySelectorAll("h1, h2, h3, h4, span, div, p");
    for (const node of candidates) {
      const text = (node && node.textContent ? node.textContent : "").trim();
      if (text === "Chainlit" || (text.includes("Chainlit") && text.length <= 30)) {
        node.textContent = ASSISTANT_BRAND;
      }
    }

    if (typeof document.title === "string") {
      document.title = document.title.replace(/Chainlit/g, ASSISTANT_BRAND);
    }
  }

  function getInputElement() {
    return (
      document.querySelector("textarea") ||
      document.querySelector("[contenteditable='true'][role='textbox']") ||
      document.querySelector("[contenteditable='true']")
    );
  }

  function setInputValue(element, value) {
    if (!element) return;
    const text = (value || "").trim();
    const tag = (element.tagName || "").toLowerCase();

    if (tag === "textarea" || tag === "input") {
      element.value = text;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }

    element.textContent = text;
    element.dispatchEvent(new InputEvent("input", { bubbles: true, data: text }));
  }

  function getComposerContext() {
    const input = getInputElement();
    if (!input) return null;

    const composer = input.closest("form") || input.parentElement;
    if (!composer) return null;

    const sendButton =
      composer.querySelector("button[type='submit']") ||
      Array.from(composer.querySelectorAll("button")).find((button) => {
        const label = (button.getAttribute("aria-label") || "").toLowerCase();
        return label.includes("send") || label.includes("submit");
      });

    if (!sendButton) return null;

    return { input, composer, sendButton };
  }

  function hideBuiltInRecorder(composer) {
    if (!composer) return;
    const buttons = composer.querySelectorAll("button");
    for (const button of buttons) {
      const label = (button.getAttribute("aria-label") || "").toLowerCase();
      if (label.includes("record") || label.includes("audio") || label.includes("voice")) {
        button.style.display = "none";
      }
    }
  }

  function updateMicButton(button) {
    if (!button) return;
    button.textContent = listening ? "Stop" : "Mic";
    button.style.background = listening ? "#d94b4b" : "#147f5a";
  }

  function submitTranscript() {
    if (!finalTranscript) return;
    const context = getComposerContext();
    if (!context) return;

    setInputValue(context.input, finalTranscript);
    window.requestAnimationFrame(() => {
      const fresh = getComposerContext();
      if (fresh && !fresh.sendButton.disabled) {
        fresh.sendButton.click();
      }
    });
  }

  function ensureRecognition() {
    if (!SpeechRecognition || recognition) return;

    recognition = new SpeechRecognition();
    recognition.lang = "en-US";
    recognition.continuous = false;
    recognition.interimResults = true;

    recognition.onresult = function (event) {
      let text = "";
      for (let i = 0; i < event.results.length; i += 1) {
        text += event.results[i][0].transcript;
      }
      finalTranscript = text.trim();
      const context = getComposerContext();
      if (context) {
        setInputValue(context.input, finalTranscript);
      }
    };

    recognition.onend = function () {
      listening = false;
      updateMicButton(document.getElementById(MIC_BUTTON_ID));
      submitTranscript();
    };

    recognition.onerror = function () {
      listening = false;
      updateMicButton(document.getElementById(MIC_BUTTON_ID));
    };
  }

  function ensureMicButton() {
    const context = getComposerContext();
    if (!context) return;

    hideBuiltInRecorder(context.composer);

    let button = document.getElementById(MIC_BUTTON_ID);
    if (!button) {
      button = document.createElement("button");
      button.id = MIC_BUTTON_ID;
      button.type = "button";
      button.style.height = "34px";
      button.style.minWidth = "54px";
      button.style.padding = "0 12px";
      button.style.border = "none";
      button.style.borderRadius = "10px";
      button.style.color = "#ffffff";
      button.style.fontWeight = "600";
      button.style.fontSize = "13px";
      button.style.marginRight = "8px";
      button.style.cursor = "pointer";
      button.style.whiteSpace = "nowrap";
      button.title = "Speak to text";

      button.addEventListener("click", function () {
        ensureRecognition();
        if (!recognition) {
          return;
        }

        if (listening) {
          recognition.stop();
          listening = false;
        } else {
          finalTranscript = "";
          try {
            recognition.start();
            listening = true;
          } catch (_error) {
            listening = false;
          }
        }

        updateMicButton(button);
      });
    }

    updateMicButton(button);
    const targetParent = context.sendButton.parentElement;
    if (targetParent && (button.parentElement !== targetParent || button.nextSibling !== context.sendButton)) {
      targetParent.insertBefore(button, context.sendButton);
    }
  }

  function syncUi() {
    replaceBrandingText();
    ensureMicButton();
  }

  function init() {
    syncUi();

    const observer = new MutationObserver(function () {
      syncUi();
    });

    observer.observe(document.body, {
      childList: true,
      subtree: true,
    });

    window.setInterval(syncUi, 1200);
  }

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
