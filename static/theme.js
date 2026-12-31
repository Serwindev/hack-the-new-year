/* Theme preference and switch-origin reveal. */
(() => {
  const root = document.documentElement;
  const key = 'theophorous-theme';
  const system = matchMedia('(prefers-color-scheme: dark)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let chosen = false, activeTransition = null, fadeTimer;
  try { chosen = ['light', 'dark'].includes(localStorage.getItem(key)); } catch {}

  function apply(theme, save = false) {
    root.dataset.theme = theme;
    document.querySelectorAll('.theme-switch').forEach(button => {
      button.setAttribute('aria-checked', String(theme === 'dark'));
    });
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === 'dark' ? '#162447' : '#f3e4df';
    if (save) {
      chosen = true;
      try { localStorage.setItem(key, theme); } catch {}
    }
  }

  function changeTheme(button) {
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    activeTransition?.skipTransition();
    const supportsReveal = document.startViewTransition &&
      CSS.supports('selector(::view-transition-new(root))') && !reduced.matches;
    if (supportsReveal) {
      const rect = button.querySelector('.theme-track').getBoundingClientRect();
      const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
      const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      const transition = document.startViewTransition(() => apply(next, true));
      activeTransition = transition;
      transition.ready.then(() => {
        for (let i = 0; i < 2; i++) {
          const ring = document.createElement('div');
          ring.className = 'theme-ripple';
          const size = radius * 2;
          Object.assign(ring.style, { left: x + 'px', top: y + 'px', width: size + 'px', height: size + 'px' });
          ring.style.setProperty('--ripple-color', next === 'dark' ? '#e43f5a' : '#eab2a0');
          document.body.appendChild(ring);
          const wave = ring.animate([
            { transform: 'translate(-50%,-50%) scale(0)', opacity: 0 },
            { opacity: .6, offset: .2 },
            { transform: 'translate(-50%,-50%) scale(1)', opacity: 0 }
          ], { duration: 800, delay: i * 110, easing: 'cubic-bezier(.18,.65,.25,1)' });
          wave.finished.catch(() => {}).finally(() => ring.remove());
        }
        document.documentElement.animate(
          { clipPath: ['circle(0px at ' + x + 'px ' + y + 'px)', 'circle(' + radius + 'px at ' + x + 'px ' + y + 'px)'] },
          { duration: 850, easing: 'cubic-bezier(.18,.65,.25,1)', pseudoElement: '::view-transition-new(root)' }
        );
      }).catch(() => {});
      transition.finished.catch(() => {}).finally(() => {
        if (activeTransition === transition) activeTransition = null;
      });
    } else {
      if (!reduced.matches) {
        root.classList.add('theme-fade');
        clearTimeout(fadeTimer);
        fadeTimer = setTimeout(() => root.classList.remove('theme-fade'), 400);
      }
      apply(next, true);
    }
  }

  document.querySelectorAll('.theme-switch').forEach(button => {
    button.addEventListener('click', () => changeTheme(button));
  });
  apply(root.dataset.theme || (system.matches ? 'dark' : 'light'));
  system.addEventListener('change', e => { if (!chosen) apply(e.matches ? 'dark' : 'light'); });
  addEventListener('storage', e => {
    if (e.key !== key && e.key !== null) return;
    chosen = e.newValue === 'dark' || e.newValue === 'light';
    apply(chosen ? e.newValue : system.matches ? 'dark' : 'light');
  });
})();
