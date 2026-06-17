// Lightweight accessibility + toggle behavior for GIS layer controls
// - Adds keyboard focus management and focus trap when the drawer is open
// - Persists open/closed state in localStorage for small screens
// - Supports Escape to close, Tab trapping, and arrow navigation for radio groups

(function () {
  const PANEL_ID = 'layer-controls';
  const TOGGLE_ID = 'layer-toggle';
  const STORAGE_KEY = 'gis_layer_controls_open_v1';

  function qs(sel, ctx = document) { return ctx.querySelector(sel); }
  function qsa(sel, ctx = document) { return Array.from(ctx.querySelectorAll(sel)); }

  const panel = document.getElementById(PANEL_ID);
  const toggle = document.getElementById(TOGGLE_ID);
  if (!panel || !toggle) return; // nothing to do

  // Overlay to catch outside clicks on mobile when the drawer is open
  let overlay = null;
  function makeOverlay() {
    overlay = document.createElement('div');
    overlay.className = 'layer-overlay';
    overlay.tabIndex = -1;
    Object.assign(overlay.style, {
      position: 'fixed', left: 0, top: 0, right: 0, bottom: 0,
      background: 'rgba(0,0,0,0.22)', zIndex: 1200
    });
    overlay.addEventListener('click', () => closePanel('overlay'));
    return overlay;
  }

  function isOpen() {
    return panel.classList.contains('open');
  }

  // Focusable elements inside the panel
  function getFocusable() {
    return qsa('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])', panel)
      .filter(el => el.offsetParent !== null);
  }

  let prevFocus = null;

  function openPanel() {
    prevFocus = document.activeElement;
    panel.classList.add('open');
    panel.setAttribute('aria-hidden', 'false');
    toggle.setAttribute('aria-expanded', 'true');
    localStorage.setItem(STORAGE_KEY, 'true');

    // add overlay so taps outside close it on mobile
    if (!overlay) makeOverlay();
    document.body.appendChild(overlay);

    // prevent page from scrolling behind panel
    document.body.classList.add('layer-drawer-open');

    // focus the first focusable element in the panel
    const focusables = getFocusable();
    if (focusables.length) focusables[0].focus();

    // start listening for keyboard-trap inside the panel
    panel.addEventListener('keydown', trapTab);
    panel.addEventListener('keydown', handlePanelKeydown);
  }

  function closePanel(reason) {
    panel.classList.remove('open');
    panel.setAttribute('aria-hidden', 'true');
    toggle.setAttribute('aria-expanded', 'false');
    localStorage.setItem(STORAGE_KEY, 'false');

    // remove overlay
    if (overlay && overlay.parentNode) overlay.parentNode.removeChild(overlay);
    document.body.classList.remove('layer-drawer-open');

    // restore focus
    try { if (prevFocus && prevFocus.focus) prevFocus.focus(); }
    catch (e) { toggle.focus(); }

    panel.removeEventListener('keydown', trapTab);
    panel.removeEventListener('keydown', handlePanelKeydown);
  }

  function trapTab(e) {
    if (e.key !== 'Tab') return;
    const focusables = getFocusable();
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];

    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
      return;
    }

    if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
      return;
    }
  }

  // Panel specific key behaviour: Esc closes, ArrowLeft/Right for radio groups, Enter/Space handled by native input
  function handlePanelKeydown(e) {
    if (e.key === 'Escape') {
      e.preventDefault();
      closePanel('escape');
      return;
    }

    // handle arrow navigation for radio groups (base layers)
    const tgt = e.target;
    if (tgt && tgt.matches && tgt.matches('input[type="radio"].base-layer')) {
      const radios = qsa('input[type="radio"].base-layer', panel);
      const index = radios.indexOf(tgt);
      if (index >= 0 && (e.key === 'ArrowRight' || e.key === 'ArrowDown')) {
        e.preventDefault();
        const next = radios[(index + 1) % radios.length];
        next.focus();
        next.checked = true;
        next.dispatchEvent(new Event('change', { bubbles: true }));
      }
      if (index >= 0 && (e.key === 'ArrowLeft' || e.key === 'ArrowUp')) {
        e.preventDefault();
        const prev = radios[(index - 1 + radios.length) % radios.length];
        prev.focus();
        prev.checked = true;
        prev.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }
  }

  // Toggle behavior
  toggle.addEventListener('click', () => {
    if (isOpen()) closePanel('toggle'); else openPanel();
  });

  // close when clicking outside if not using overlay due to layout differences
  document.addEventListener('click', (e) => {
    if (!isOpen()) return;
    if (!panel.contains(e.target) && !toggle.contains(e.target)) {
      closePanel('outside-click');
    }
  });

  // close on window resize if desktop layout (to avoid awkward open states)
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (window.innerWidth > 768 && isOpen()) {
        // on desktop we want the panel visible in the layout, so keep it open but remove overlay if any
        if (overlay && overlay.parentNode) overlay.parentNode.removeChild(overlay);
        document.body.classList.remove('layer-drawer-open');
      }
    }, 150);
  });

  // Restore persisted preference on load
  if (window.innerWidth <= 768) {
    const wantOpen = localStorage.getItem(STORAGE_KEY) === 'true';
    if (wantOpen) openPanel(); else {
      panel.classList.remove('open');
      panel.setAttribute('aria-hidden', 'true');
      toggle.setAttribute('aria-expanded', 'false');
    }
  } else {
    // ensure panel is not hidden on desktop (it should be placed in the layout)
    panel.setAttribute('aria-hidden', 'false');
    toggle.setAttribute('aria-expanded', 'true');
  }

  // Small helper: allow toggle via keyboard when map has focus and user presses "L"
  // but avoid interfering when typing into inputs
  document.addEventListener('keydown', (e) => {
    if (e.key.toLowerCase() === 'l' && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)) {
      // don't clobber other uses when meta/control pressed
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      if (isOpen()) closePanel('keyboard'); else openPanel();
    }
  });

})();
