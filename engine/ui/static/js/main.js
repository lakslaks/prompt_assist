/* prompt-engine main.js
   Responsibilities:
   - Live {{slot}} highlighting in template editors
   - Toast notification system
   - Tab panel switching
   - HTMX event hooks
*/

// ------------------------------------------------------------------ //
// Slot highlighter                                                     //
// Live-highlights {{variable}} tokens in textarea via a read-only     //
// overlay div. The signature interaction of the workbench.            //
// ------------------------------------------------------------------ //

const SLOT_RE = /\{\{(\s*\w+\s*)\}\}/g;

function buildHighlightedHTML(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(SLOT_RE, (_, name) =>
      `<span class="slot-highlight">{{${name.trim()}}}</span>`
    )
    // Preserve newlines for the overlay to match textarea layout
    .replace(/\n/g, "<br>");
}

function initSlotHighlighter(textarea) {
  const wrap = textarea.closest(".template-editor-wrap");
  if (!wrap) return;

  let overlay = wrap.querySelector(".slot-overlay");
  if (!overlay) {
    overlay = document.createElement("div");
    overlay.className = "slot-overlay";
    // Mirror textarea styles so overlay aligns perfectly
    overlay.setAttribute("aria-hidden", "true");
    wrap.appendChild(overlay);
  }

  function sync() {
    overlay.innerHTML = buildHighlightedHTML(textarea.value);
  }

  textarea.addEventListener("input", sync);
  sync();
}

// Also live-update the preview panel if present
function initLivePreview(textarea) {
  const previewId = textarea.dataset.preview;
  if (!previewId) return;

  const preview = document.getElementById(previewId);
  if (!preview) return;

  function renderPreview() {
    const text = textarea.value;
    if (!text.trim()) {
      preview.innerHTML = '<span class="preview-empty">Template preview will appear here.</span>';
      return;
    }
    preview.innerHTML = buildHighlightedHTML(text);
  }

  textarea.addEventListener("input", renderPreview);
  renderPreview();
}

// ------------------------------------------------------------------ //
// Toast                                                                //
// ------------------------------------------------------------------ //

let toastTimer = null;

function showToast(message, type = "success") {
  const toast = document.getElementById("toast");
  if (!toast) return;

  toast.textContent = message;
  toast.className = `toast toast--visible toast--${type}`;

  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.className = "toast";
  }, 3000);
}

// ------------------------------------------------------------------ //
// Tab switcher                                                         //
// ------------------------------------------------------------------ //

function initTabs(container) {
  const tabs = container.querySelectorAll(".tab[data-tab]");
  const panels = container.querySelectorAll(".tab-panel[data-tab]");

  tabs.forEach(tab => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;

      tabs.forEach(t => t.classList.toggle("tab--active", t.dataset.tab === target));
      panels.forEach(p => p.classList.toggle("tab-panel--active", p.dataset.tab === target));
    });
  });

  // Activate first tab by default
  if (tabs.length > 0 && !container.querySelector(".tab--active")) {
    tabs[0].classList.add("tab--active");
    panels[0]?.classList.add("tab-panel--active");
  }
}

// ------------------------------------------------------------------ //
// Bootstrap on DOM ready and after HTMX swaps                         //
// ------------------------------------------------------------------ //

function bootstrap(root = document) {
  root.querySelectorAll(".template-editor").forEach(ta => {
    initSlotHighlighter(ta);
    initLivePreview(ta);
  });

  root.querySelectorAll(".tab-group").forEach(initTabs);
}

document.addEventListener("DOMContentLoaded", () => bootstrap());

// Re-run after any HTMX content swap
document.body.addEventListener("htmx:afterSwap", e => bootstrap(e.detail.elt));

// ------------------------------------------------------------------ //
// HTMX response hooks                                                  //
// ------------------------------------------------------------------ //

document.body.addEventListener("htmx:afterRequest", e => {
  const xhr = e.detail.xhr;
  const trigger = e.detail.requestConfig?.headers?.["HX-Trigger"];

  // Show toast from HX-Trigger header if present
  if (trigger) {
    try {
      const payload = JSON.parse(trigger);
      if (payload.showToast) {
        showToast(payload.showToast.message, payload.showToast.type || "success");
      }
    } catch (_) {}
  }
});

// Expose for inline use
window.showToast = showToast;
