let issues = [], top1 = null;
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path, options={}) { const r = await fetch(path, options); if (!r.ok) throw new Error((await r.json()).detail || 'Request failed'); return r.json(); }
const GROUPS = {ready:'Ready to investigate', waiting:'Waiting on details', judge:'Needs your judgement', closed:'Closed'};
const level = p => p >= 70 ? 'High' : p >= 45 ? 'Medium' : 'Low';
const gaps = i => i.group === 'closed' ? '-' : i.empty ? 'Nothing given' : i.missing.length ? `${i.missing.length} detail${i.missing.length > 1 ? 's' : ''}` : 'None found';
function render() {
  const open = issues.filter(i => i.state !== 'closed'), g = $('state').value, sort = $('sort').value;
  const count = k => open.filter(i => i.group === k).length;
  $('total').textContent = open.length; $('priority').textContent = open.filter(i => i.priority >= 70).length;
  $('estimate').textContent = count('ready'); $('open').textContent = count('waiting');
  const rows = issues.filter(i => g === 'all' ? i.state !== 'closed' : i.group === g)
    .sort((a, b) => sort === 'priority' ? b.priority - a.priority : (sort === 'newest' ? -1 : 1) * a.updated_at.localeCompare(b.updated_at));
  $('shown').textContent = `${rows.length} issues`;
  $('issueRows').innerHTML = rows.map(i => `<tr tabindex="0" aria-label="Review issue ${i.number}: ${esc(i.title)}" onclick="openIssue(${i.id})"><td><div class="issue-title">#${i.number} · ${esc(i.title)}</div><div class="issue-sub">${esc(i.repository)}</div><div class="group">${GROUPS[i.group]}</div></td><td><span class="tag">${i.kind}</span></td><td>${level(i.priority)}</td><td>${gaps(i)}</td><td class="arrow">↗</td></tr>`).join('') || '<tr><td colspan="5" class="empty">Nothing here.</td></tr>';
  top1 = [...open].sort((a, b) => (a.group !== 'ready') - (b.group !== 'ready') || b.priority - a.priority)[0];
  $('nextAction').innerHTML = top1 ? `<b>#${top1.number} · ${esc(top1.title)}</b><br><br>${esc(top1.next_step)}` : 'No open issues.';
  $('openTop').disabled = !top1;
  $('nextReason').textContent = top1 ? `${GROUPS[top1.group]}, ${level(top1.priority).toLowerCase()} priority.` : '';
}
function openTopIssue() { if (top1) openIssue(top1.id); }
let issueLoad = 0, searchTimer;
function queueIssueSearch() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadIssues(false), 300);
}
async function loadIssues(includeActivity=true) {
  const request = ++issueLoad;
  const activity = includeActivity ? api('/api/events').catch(() => null) : Promise.resolve(null);
  try {
    const rows = await api(`/api/issues?q=${encodeURIComponent($('search').value)}&repo=${encodeURIComponent($('repo').value || 'all')}`);
    if (request !== issueLoad) return;
    issues = rows; render();
    const ev = await activity;
    if (ev && request === issueLoad) $('activity').innerHTML = ev.map(e => `<div class="activity-item">${esc(e.summary)}<small>${new Date(e.created_at).toLocaleString()}</small></div>`).join('') || '<div class="empty">No activity yet.</div>';
  } catch (e) {
    if (request === issueLoad) notify(e.message || 'Could not load issues. Please retry.', true);
  }
}

let modalOrigin = null, issueRequest = 0, currentView = null, briefController = null;
function issueQuery(issue) {
  if (!issue?.repository || !issue.number) return '';
  return '?' + new URLSearchParams({repo: issue.repository, number: String(issue.number)});
}
async function openIssue(id) {
  const request = ++issueRequest, origin = document.activeElement;
  briefController?.abort();
  if (origin?.matches('button')) busy(origin, true); else origin?.setAttribute('aria-busy','true');
  try {
    const i = await api(`/api/issues/${id}${issueQuery(issues.find(row => row.id === id))}`);
    if (request !== issueRequest) return;
    modalOrigin = origin;
    let githubUrl = '';
    try { const url = new URL(i.url); if (url.protocol === 'https:' && url.hostname === 'github.com') githubUrl = url.href; } catch {}
    $('modalContent').innerHTML = `<div class="eyebrow">${esc(i.repository)} · ISSUE #${i.number}</div><h2 id="issue-title">${esc(i.title)}</h2>
      <div class="detail-grid"><div class="detail-box"><small>PRIORITY</small><b>${level(i.priority)}</b></div><div class="detail-box"><small>TYPE</small><b>${i.kind}</b></div></div>
      <div class="mini-label">YOUR NEXT STEP</div><p id="issue-next-step">${esc(i.next_step)}</p><div class="mini-label">SUMMARY</div><p id="issue-summary">${esc(i.summary)}</p>
      <div class="mini-label">MISSING DETAILS</div><p>${i.empty ? 'Nothing given. ' : ''}${esc(i.missing.join(', ')) || (i.empty ? '' : 'None found by the check.')}</p>
      
      ${githubUrl ? `<a class="github-link" href="${esc(githubUrl)}" target="_blank" rel="noopener noreferrer" aria-label="Open issue on GitHub (new tab)">
        <svg class="rocket-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4c3-2 6-2 8-2 0 2 0 5-2 8l-7 8-7-7 8-7z"/><path d="m8 10-4 1-2 5 6-2m6 2-2 6 5-2 1-5"/><circle cx="16.5" cy="7.5" r="1.5"/><path d="m6 17-3 4m6-2-2 3"/></svg>
        <span>Open on GitHub</span><span class="github-arrow" aria-hidden="true">↗</span></a>` : ''}<div id="issue-research"></div>`;
    renderMaintainer(i, id);
    $('modal').classList.add('show'); document.body.classList.add('modal-open');
    $('modal').querySelector('button').focus({preventScroll:true});
    window.renderIssueResearch?.(i.id, $('issue-research'), issueQuery(i));
    if (i.ai_available) {
      briefController = new AbortController();
      const status = document.createElement('small');
      status.id = 'brief-status'; status.setAttribute('role','status'); status.textContent = 'Enhancing summary…';
      $('issue-summary').after(status);
      api(`/api/issues/${id}/brief${issueQuery(i)}`, {signal: briefController.signal})
        .then(brief => {
          if (request !== issueRequest || !$('modal').classList.contains('show')) return;
          $('issue-summary').textContent = brief.summary;
          $('issue-next-step').textContent = brief.next_step;
          status.remove();
        }).catch(() => status.remove());
    }
  } catch (e) { notify(e.message || 'Could not open the issue.', true); }
  finally { if (origin?.matches('button')) busy(origin, false); else origin?.removeAttribute('aria-busy'); }
}
function closeModal() {
  if (!$('modal').classList.contains('show')) return;
  briefController?.abort(); briefController = null;
  $('modal').classList.remove('show'); document.body.classList.remove('modal-open');
  const origin = modalOrigin; modalOrigin = null;
  if (origin?.isConnected) requestAnimationFrame(() => origin.focus({preventScroll:true}));
}
let toastTimer, toastExit;
const toast = document.createElement('div');
toast.className = 'feedback-toast'; toast.setAttribute('role','status'); toast.setAttribute('aria-live','polite'); toast.hidden = true; document.body.appendChild(toast);
function notify(message, error=false) {
  clearTimeout(toastTimer); clearTimeout(toastExit);
  toast.textContent = message; toast.dataset.error = String(error); toast.hidden = false;
  void toast.offsetWidth; toast.classList.add('toast-show');
  toastTimer = setTimeout(() => {
    toast.classList.remove('toast-show');
    toastExit = setTimeout(() => { toast.hidden = true; }, 300);
  }, 4000);
}
function busy(button, on) { if (!button) return; button.classList.toggle('is-busy', on); if (on) button.setAttribute('aria-busy','true'); else button.removeAttribute('aria-busy'); if (button.tagName === 'BUTTON') button.disabled = on; }
async function syncNow(button) {
  if (button?.disabled) return;
  busy(button, true);
  try { await api('/api/sync', {method:'POST'}); await boot(); notify('GitHub issues refreshed.'); }
  catch (e) { notify(e.message || 'Refresh failed. Please try again.', true); }
  finally { busy(button, false); }
}
document.addEventListener('click', e => { const link = e.target.closest('a.btn[href^="/login"], a#install'); if (link && link.href && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.button === 0) busy(link, true); });
document.addEventListener('keydown', e => { if (e.target.matches('tr[tabindex]') && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); e.target.click(); } if (e.key === 'Escape') closeModal(); });
window.addEventListener('pageshow', () => document.querySelectorAll('.is-busy').forEach(el => busy(el, false)));
let bootPending = null;
function boot(refresh = false) {
  if (!bootPending) bootPending = bootView(refresh).finally(() => { bootPending = null; });
  return bootPending;
}
async function bootView(refresh = false) {
  const s = await api('/api/status' + (refresh ? '?refresh=true' : ''), {cache:'no-store'});
  const view = !s.user ? 'landing' : s.repos.length ? 'dash' : 'setup';
  for (const v of ['landing','setup','dash']) $(v).hidden = v !== view;
  if (view !== currentView) {
    currentView = view;
    if (view !== 'landing') {
      const el = $(view); el.classList.add('view-enter');
      el.addEventListener('animationend', () => el.classList.remove('view-enter'), {once:true});
    }
  }
  $('who').textContent = s.user || '';
  $('hello').textContent = `Signed in as ${s.user}`;
  if (s.slug) $('install').href = `https://github.com/apps/${encodeURIComponent(s.slug)}/installations/new`;
  if (s.installation_url) { $('install').href = s.installation_url; $('install').textContent = 'Manage GitHub installation'; }
  $('installNote').textContent = s.error ? `Could not reach GitHub: ${s.error}` : s.installation_url || s.slug ? '' : 'Set APP_SLUG in .env to enable this button.';
  if (view !== 'dash') return closeModal();
  const sel = $('repo'), cur = sel.value;
  sel.innerHTML = '<option value="all">All repositories</option>' + s.repos.map(r => `<option>${esc(r)}</option>`).join('');
  sel.value = s.repos.includes(cur) ? cur : 'all';
  await loadIssues();
}
// GitHub may return to this tab after installation, or to the configured setup URL.
function checkInstallation() {
  if (document.hidden || currentView !== 'setup') return;
  boot(true).catch(() => {
    $('installNote').textContent = 'Could not check the installation yet. We will retry automatically.';
  });
}
setInterval(checkInstallation, 10000);
addEventListener('focus', checkInstallation);
addEventListener('pageshow', checkInstallation);
document.addEventListener('visibilitychange', checkInstallation);
setInterval(() => { if (!document.hidden && currentView !== 'setup') boot().catch(() => {}); }, 60000);

document.addEventListener('keydown', e => {
  if (e.key !== 'Tab' || !$('modal').classList.contains('show')) return;
  const items = [...$('modal').querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), [tabindex="0"]')].filter(el => el.getClientRects().length);
  if (!items.length) { e.preventDefault(); return; }
  if (e.shiftKey && document.activeElement === items[0]) { e.preventDefault(); items[items.length-1].focus(); }
  else if (!e.shiftKey && document.activeElement === items[items.length-1]) { e.preventDefault(); items[0].focus(); }
});


/* Start the session check once deferred scripts have loaded. */
boot(new URLSearchParams(location.search).has("installation_id")).catch(() => {
  $('landing').hidden = false;
  notify('Could not open your dashboard. Check your connection and refresh to retry.', true);
});

function renderMaintainer(issue, id) {
  const panel = document.createElement('section');
  panel.className = 'maintainer-tools';
  panel.innerHTML = '<h3>Maintainer controls</h3><p>Review suggestions before posting to GitHub.</p>' +
    '<div class="review-buttons"><button data-action="suggestions">Find related / possible fixes</button>' +
    '<button data-action="priority_explanation">Explain priority</button><button data-action="bot_preview">Preview bot comment</button>' +
    '<button data-action="draft">Draft reply with Nebius</button><button data-action="manual">Write reply</button><button data-action="labels">Add label</button>' +
    '<button data-action="priority">Correct priority</button><button data-action="close">Close issue</button></div>' +
    '<p class="review-result" role="status"></p><div class="review-input"></div>';
  $('modalContent').appendChild(panel);
  const result = panel.querySelector('.review-result'), input = panel.querySelector('.review-input');
  async function request(action, data={}) {
    return api('/api/issues/' + id + '/review' + issueQuery(issue), {
      method:'POST', headers:{'Content-Type':'application/json','X-Theophorous-Action':'1'},
      body:JSON.stringify({action, ...data})
    });
  }
  function button(text, fn) {
    const b = document.createElement('button'); b.textContent = text;
    b.onclick = async () => { b.disabled = true; try { await fn(); } catch(e) { result.textContent = e.message; } finally { b.disabled = false; } };
    return b;
  }
  function editor(text) {
    const area = document.createElement('textarea'); area.value = text || ''; area.rows = 5;
    area.setAttribute('aria-label','Edit reply before posting');
    input.append(area, button('Approve and post reply', async () => {
      if (!area.value.trim()) { result.textContent = 'Enter a reply first.'; return; }
      const r = await request('reply', {body:area.value}); result.textContent = r.message; input.replaceChildren(); notify(r.message);
    }));
  }
  panel.querySelectorAll('[data-action]').forEach(b => {
    b.onclick = async () => {
      const action = b.dataset.action;
      input.replaceChildren(); result.textContent = '';
      if (action === 'close' && !confirm('Close this issue on GitHub?')) return;
      if (action === 'manual') { editor(''); return; }
      if (action === 'priority') {
        const field = document.createElement('input'); field.type = 'number'; field.min = '0'; field.max = '100'; field.value = issue.priority;
        field.setAttribute('aria-label','Priority score');
        input.append(field, button('Save priority', async () => {
          const r = await request('priority', {priority:Number(field.value)}); result.textContent = r.message; notify(r.message); input.replaceChildren(); loadIssues();
        })); return;
      }
      b.disabled = true; result.textContent = 'Working…';
      try {
        const r = await request(action);
        if (action === 'draft' || action === 'bot_preview') {
          result.textContent = r.message || (r.available === false ? 'AI unavailable.' : 'Edit the draft before posting.');
          if (r.draft) editor(r.draft);
        } else if (action === 'priority_explanation') {
          result.textContent = r.available ? r.level + ' · Uncertainty ' + Math.round(r.uncertainty * 100) + '% · ' + r.reason + (r.evidence ? ' Evidence: “' + r.evidence + '”' : ' No supporting sentence found.') : r.message;
        } else if (action === 'suggestions') {
          result.textContent = (r.matches.length ? 'Possible duplicates: ' + r.matches.map(x => '#' + x.number + ' ' + x.why).join('; ') : 'No confirmed similar candidates found.') +
            (r.fix ? ' May already be fixed: ' + r.fix.why + ' ' + r.fix.url : '') + (r.errors.length ? ' ' + r.errors.join(' ') : '');
        } else if (action === 'labels') {
          result.textContent = 'Choose a label to add.';
          const sel = document.createElement('select'); sel.setAttribute('aria-label','GitHub label');
          r.labels.forEach(name => { const opt = document.createElement('option'); opt.value = name; opt.textContent = name; sel.append(opt); });
          input.append(sel, button('Add selected label', async () => { const v = await request('label', {labels:[sel.value]}); result.textContent = v.message; input.replaceChildren(); notify(v.message); }));
        } else if (action === 'close') { notify(r.message); closeModal(); loadIssues(); }
      } catch(e) { result.textContent = b.textContent + ": " + e.message; } finally { b.disabled = false; }
    };
  });
}


/* Scroll-linked movement, including touch screens. */
(() => {
  const hero = document.querySelector('.hero');
  const copy = hero?.querySelector('.hero-copy');
  const panel = hero?.querySelector('.demo');
  const progress = document.querySelector('.scroll-progress');
  const sections = [...document.querySelectorAll('#landing section')];
  if (!hero || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  let scheduled = false;
  function update() {
    scheduled = false;
    const y = Math.max(0, scrollY);
    const amount = Math.min(y, hero.offsetHeight);
    if (copy) copy.style.setProperty('--layer-offset', (amount * .32) + 'px');
    if (panel) panel.style.setProperty('--layer-offset', (amount * .08) + 'px');
    sections.forEach(section => {
      const rect = section.getBoundingClientRect();
      const offset = Math.max(0, Math.min(64, (rect.top - innerHeight * .45) * .18));
      section.style.setProperty('--section-offset', offset + 'px');
    });
    const total = Math.max(1, document.documentElement.scrollHeight - innerHeight);
    if (progress) progress.style.transform = 'scaleX(' + Math.min(1, y / total) + ')';
  }
  function schedule() { if (!scheduled) { scheduled = true; requestAnimationFrame(update); } }
  addEventListener('scroll', schedule, {passive:true});
  addEventListener('resize', schedule, {passive:true});
  schedule();
})();
