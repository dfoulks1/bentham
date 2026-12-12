/**
 * @file The icon set: small inline SVGs, so the interface needs no icon font and no network.
 *
 * Loaded as a classic script on every page. Any element with a `data-icon="name"` attribute
 * gets that icon as its content when {@link BenthamIcons.hydrate} runs (the pages call it once
 * on load). Icons draw with `currentColor`, so they follow the theme and the button's state.
 * A button that has only an icon must carry a `title` (the tooltip) and an `aria-label`.
 *
 * Exposes one global, `BenthamIcons`, with `svg`, `hydrate` and `names`.
 */
(function () {
  const P = {
    pause: '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    play: '<polygon points="6 4 20 12 6 20"/>',
    clear: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 10v6M14 10v6"/>',
    fold: '<path d="M7 11l5-5 5 5M7 18l5-5 5 5"/>',
    unfold: '<path d="M7 6l5 5 5-5M7 13l5 5 5-5"/>',
    reset: '<path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5"/>',
    help: '<circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
    system: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
    power: '<path d="M12 2v10M18.4 6.6a9 9 0 1 1-12.8 0"/>',
    download: '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>',
    back: '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    restart: '<path d="M21 12a9 9 0 1 1-3-6.7M21 4v5h-5"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
    shield: '<path d="M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5z"/><path d="M9 12l2 2 4-4"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    edit: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="1"/>',
  };

  /**
   * One icon as an SVG string.
   * @param {string} name - A key of {@link BenthamIcons.names}.
   * @param {number} [size=16] - Width and height in pixels.
   * @returns {string} SVG markup, or the empty string for an unknown name.
   */
  function svg(name, size = 16) {
    return P[name] ? `<svg class="ico" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name]}</svg>` : '';
  }

  /**
   * Fill every `[data-icon]` element under `root` with its icon. Safe to call again: an element is re-filled with the same icon.
   * @param {ParentNode} [root=document]
   */
  function hydrate(root = document) {
    root.querySelectorAll('[data-icon]').forEach((el) => { el.innerHTML = svg(el.dataset.icon) + (el.dataset.word ? `<span class="iw">${el.dataset.word}</span>` : ''); });
  }

  window.BenthamIcons = { svg, hydrate, names: Object.keys(P) };
})();
