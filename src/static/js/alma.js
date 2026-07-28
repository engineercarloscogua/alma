(() => {
  const body = document.body;
  const menuButton = document.querySelector(".menu-toggle");
  const navigation = document.querySelector("#main-navigation");
  const helpPanel = document.querySelector("[data-help-panel]");
  const helpOpen = document.querySelector("[data-help-open]");
  const helpClose = document.querySelector("[data-help-close]");
  const helpBackdrop = document.querySelector("[data-help-backdrop]");
  const helpNudge = document.querySelector("[data-help-nudge]");
  const helpNudgeClose = document.querySelector("[data-help-nudge-close]");
  let previousFocus = null;

  const closeMenu = () => {
    if (!menuButton || !navigation) return;
    menuButton.setAttribute("aria-expanded", "false");
    navigation.classList.remove("is-open");
  };

  menuButton?.addEventListener("click", () => {
    const willOpen = menuButton.getAttribute("aria-expanded") !== "true";
    menuButton.setAttribute("aria-expanded", String(willOpen));
    navigation?.classList.toggle("is-open", willOpen);
  });

  navigation?.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", closeMenu);
  });

  const openHelp = () => {
    if (!helpPanel || !helpOpen || !helpBackdrop) return;
    previousFocus = document.activeElement;
    helpPanel.setAttribute("aria-hidden", "false");
    helpPanel.inert = false;
    helpOpen.setAttribute("aria-expanded", "true");
    helpBackdrop.hidden = false;
    body.classList.add("help-is-open");
    helpClose?.focus();
  };

  const closeHelp = () => {
    if (!helpPanel || !helpOpen || !helpBackdrop) return;
    helpPanel.setAttribute("aria-hidden", "true");
    helpPanel.inert = true;
    helpOpen.setAttribute("aria-expanded", "false");
    helpBackdrop.hidden = true;
    body.classList.remove("help-is-open");
    if (previousFocus instanceof HTMLElement) previousFocus.focus();
  };

  helpOpen?.addEventListener("click", openHelp);
  helpClose?.addEventListener("click", closeHelp);
  helpBackdrop?.addEventListener("click", closeHelp);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeHelp();
      closeMenu();
    }
  });

  const preference = {
    get(key) {
      try {
        return window.localStorage.getItem(key);
      } catch {
        return null;
      }
    },
    set(key, value) {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        // La preferencia es opcional; la ayuda funciona aunque no pueda guardarse.
      }
    },
  };

  if (helpNudge && preference.get("alma-help-nudge-dismissed") === "1") {
    helpNudge.hidden = true;
  }

  helpNudgeClose?.addEventListener("click", () => {
    if (helpNudge) helpNudge.hidden = true;
    preference.set("alma-help-nudge-dismissed", "1");
  });
})();
