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

/**
 * Promise-based replacement for window.confirm using #confirm-dialog.
 * @param {{ title: string, message: string, details?: string[], confirmLabel?: string, cancelLabel?: string }} opts
 * @returns {Promise<boolean>}
 */
export function confirmDialog({ title, message, details = [], confirmLabel = "Confirmar", cancelLabel = "Cancelar" }) {
  const dialog = /** @type {HTMLDialogElement | null} */ (document.getElementById("confirm-dialog"));
  const titleEl = document.getElementById("confirm-title");
  const msgEl = document.getElementById("confirm-message");
  const listEl = document.getElementById("confirm-details");
  const okBtn = document.getElementById("confirm-ok");
  const cancelBtn = document.getElementById("confirm-cancel");
  if (!dialog || !titleEl || !msgEl || !listEl || !okBtn || !cancelBtn) {
    return Promise.resolve(window.confirm(message));
  }
  titleEl.textContent = title;
  msgEl.textContent = message;
  listEl.replaceChildren(
    ...details.map((d) => {
      const li = document.createElement("li");
      li.textContent = d;
      return li;
    }),
  );
  listEl.classList.toggle("hidden", details.length === 0);
  okBtn.textContent = confirmLabel;
  cancelBtn.textContent = cancelLabel;

  return new Promise((resolve) => {
    let result = false;
    const onOk = () => {
      result = true;
      dialog.close();
    };
    const onCancel = () => dialog.close();
    const onClose = () => {
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      dialog.removeEventListener("close", onClose);
      resolve(result);
    };
    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
    dialog.addEventListener("close", onClose);
    dialog.showModal();
    cancelBtn.focus();
  });
}

/** @param {HTMLElement} btn */
export function markOpener(btn) {
  const id = `f-${Math.random().toString(36).slice(2)}`;
  btn.dataset.focusId = id;
  return id;
}