/**
 * @file Theme handling shared by the dashboard and the help pages.
 *
 * Loaded as a classic (blocking) script in the page head, so the theme is applied before
 * the first paint and the page never flashes the wrong colours. The choice is cached in
 * localStorage for that instant, and stored in the database (`/api/prefs`) as the source
 * of truth, so it follows you across browsers. `system` removes the override and lets the
 * CSS follow the operating system's light/dark setting.
 *
 * Exposes one global, `BenthamTheme`, with `get`, `set`, `apply`, `sync` and `bind`.
 */
(function () {
  const KEY = 'bentham.theme', MODES = ['system', 'dark', 'light'];

  /**
   * Apply a theme to the document without saving it.
   * @param {'system'|'dark'|'light'} mode - `system` clears the override.
   */
  function apply(mode) {
    if (mode === 'dark' || mode === 'light') document.documentElement.dataset.theme = mode;
    else delete document.documentElement.dataset.theme;
  }

  /**
   * The cached theme choice.
   * @returns {'system'|'dark'|'light'} `system` if nothing was ever chosen in this browser.
   */
  function get() {
    const v = localStorage.getItem(KEY);
    return MODES.includes(v) ? v : 'system';
  }

  /**
   * Choose a theme: apply it, cache it, and store it in the database.
   * The save is best-effort; the theme still changes if the server is unreachable.
   * @param {'system'|'dark'|'light'} mode
   * @returns {Promise<void>}
   */
  async function set(mode) {
    if (!MODES.includes(mode)) return;
    localStorage.setItem(KEY, mode);
    apply(mode);
    try {
      await fetch('/api/prefs', { method: 'PUT', headers: { 'content-type': 'application/json', 'X-Bentham': '1' }, body: JSON.stringify({ theme: mode }) });
    } catch (e) { /* offline: keep the local choice */ }
  }

  /**
   * Adopt the theme stored in the database, if it differs from the cached one.
   * @returns {Promise<'system'|'dark'|'light'>} The theme now in effect.
   */
  async function sync() {
    try {
      const { theme } = await (await fetch('/api/prefs')).json();
      if (MODES.includes(theme) && theme !== get()) { localStorage.setItem(KEY, theme); apply(theme); }
    } catch (e) { /* keep the cached theme */ }
    return get();
  }

  /**
   * Wire a theme control: show the current choice, save changes, and adopt the stored one on load.
   * Accepts either a container of buttons that each have a `data-theme` attribute (the icon
   * switch in the header) or a `<select>` whose option values are `system`, `dark` and `light`.
   * @param {HTMLElement} el - The container or the select.
   */
  function bind(el) {
    const show = (m) => {
      if (el.tagName === 'SELECT') el.value = m;
      else el.querySelectorAll('[data-theme]').forEach((b) => { b.classList.toggle('on', b.dataset.theme === m); b.setAttribute('aria-checked', String(b.dataset.theme === m)); });
    };
    show(get());
    if (el.tagName === 'SELECT') el.addEventListener('change', () => { set(el.value); });
    else el.addEventListener('click', (e) => { const b = e.target.closest('[data-theme]'); if (b) { set(b.dataset.theme); show(b.dataset.theme); } });
    sync().then(show);
  }

  apply(get());
  window.BenthamTheme = { get, set, apply, sync, bind };
})();
