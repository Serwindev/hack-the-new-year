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
        document.documentElement.animate(
          { clipPath: ['circle(0px at ' + x + 'px ' + y + 'px)', 'circle(' + radius + 'px at ' + x + 'px ' + y + 'px)'] },
          { duration: 1350, easing: 'cubic-bezier(.18,.65,.25,1)', pseudoElement: '::view-transition-new(root)' }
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

// Collapsible landing sections keep navigation available after closing.
(() => {
  const nav = document.querySelector('#landing nav');
  document.querySelectorAll('#landing section:is(#features,#how,#about)').forEach(section => {
    const content = document.createElement('div');
    const heading = section.querySelector('h2');
    if (!heading) return;
    while (heading.nextSibling) content.appendChild(heading.nextSibling);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'section-close';
    button.textContent = 'Close section';
    button.setAttribute('aria-expanded', 'true');
    section.append(content, button);
    function expand(open) {
      content.hidden = !open;
      section.classList.toggle('section-collapsed', !open);
      button.textContent = open ? 'Close section' : 'Open section';
      button.setAttribute('aria-expanded', String(open));
    }
    button.addEventListener('click', () => {
      const open = content.hidden;
      expand(open);
      if (!open) nav?.scrollIntoView({behavior: 'smooth'});
    });
    nav?.querySelectorAll('a').forEach(link => {
      if (link.hash === '#' + section.id) link.addEventListener('click', () => expand(true));
    });
  });
})();
