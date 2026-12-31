/* Theme preferences with lightweight switch feedback. */
(() => {
  const root = document.documentElement;
  const key = 'theophorous-theme';
  const system = matchMedia('(prefers-color-scheme: dark)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let chosen = false;
  try { chosen = ['light', 'dark'].includes(localStorage.getItem(key)); } catch {}
  function apply(theme, save = false) {
    root.dataset.theme = theme;
    document.querySelectorAll('.theme-switch').forEach(button => {
      button.setAttribute('aria-checked', String(theme === 'dark'));
    });
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === 'dark' ? '#171b2b' : '#f5f3fa';
    if (save) {
      chosen = true;
      try { localStorage.setItem(key, theme); } catch {}
    }
  }
  document.querySelectorAll('.theme-switch').forEach(button => {
    button.addEventListener('click', () => {
      apply(root.dataset.theme === 'dark' ? 'light' : 'dark', true);
      const track = button.querySelector('.theme-track');
      if (track && !reduced.matches) {
        track.classList.remove('rippling');
        requestAnimationFrame(() => requestAnimationFrame(() => track.classList.add('rippling')));
      }
    });
    button.querySelector('.theme-track')?.addEventListener('animationend', event => {
      if (event.animationName === 'track-ripple') event.currentTarget.classList.remove('rippling');
    });
  });
  apply(root.dataset.theme || (system.matches ? 'dark' : 'light'));
  system.addEventListener('change', e => { if (!chosen) apply(e.matches ? 'dark' : 'light'); });
  addEventListener('storage', e => {
    if (e.key !== key && e.key !== null) return;
    chosen = e.newValue === 'dark' || e.newValue === 'light';
    apply(chosen ? e.newValue : system.matches ? 'dark' : 'light');
  });
})();
