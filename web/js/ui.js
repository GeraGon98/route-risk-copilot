let toastRoot = /** @type {HTMLElement | null} */ (null);

export function ensureToastRoot() {
  if (toastRoot) return toastRoot;
  toastRoot = document.getElementById("toast-root");
  return toastRoot;
}

/** @param {string} message */
export function toast(message) {
  const root = ensureToastRoot();
  if (!root) return;
  const el = document.createElement("div");
  el.className = "toast";
  el.setAttribute("role", "status");
  el.textContent = message;
  root.appendChild(el);
  requestAnimationFrame(() => el.classList.add("visible"));
  setTimeout(() => {
    el.classList.remove("visible");
    setTimeout(() => el.remove(), 300);
  }, 4200);
}

/** @param {string} message @param {boolean} isError */
export function setBanner(message, isError) {
  const banner = document.getElementById("banner");
  if (!banner) return;
  banner.textContent = message;
  banner.classList.toggle("hidden", !message);
  banner.classList.toggle("banner-error", !!isError);
}

/** @param {HTMLElement} el */
export function skeletonBlock(el, rows = 3) {
  el.replaceChildren();
  for (let i = 0; i < rows; i += 1) {
    const d = document.createElement("div");
    d.className = "skeleton";
    el.appendChild(d);
  }
}

/** @param {HTMLDialogElement} dialog */
export function trapDialogFocus(dialog) {
  dialog.addEventListener("close", () => {
    const opener = dialog.dataset.opener;
    if (opener) {
      const node = document.querySelector(`[data-focus-id="${opener}"]`);
      if (node instanceof HTMLElement) node.focus();
    }
  });
}

/** @param {HTMLElement} btn */
export function markOpener(btn) {
  const id = `f-${Math.random().toString(36).slice(2)}`;
  btn.dataset.focusId = id;
  return id;
}