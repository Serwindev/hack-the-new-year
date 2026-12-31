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
async function loadIssues() {
  issues = await api(`/api/issues?q=${encodeURIComponent($('search').value)}&repo=${encodeURIComponent($('repo').value || 'all')}`); render();
  const ev = await api('/api/events');
  $('activity').innerHTML = ev.map(e => `<div class="activity-item">${esc(e.summary)}<small>${new Date(e.created_at).toLocaleString()}</small></div>`).join('') || '<div class="empty">No activity yet.</div>';
}
async function openIssue(id) {
  try {
    const i = await api(`/api/issues/${id}`);
    $('modalContent').innerHTML = `<div class="eyebrow">${esc(i.repository)} · ISSUE #${i.number}</div><h2>${esc(i.title)}</h2>
      <div class="detail-grid"><div class="detail-box"><small>PRIORITY</small><b>${level(i.priority)}</b></div><div class="detail-box"><small>TYPE</small><b>${i.kind}</b></div></div>
      <div class="mini-label">YOUR NEXT STEP</div><p>${esc(i.next_step)}</p><div class="mini-label">SUMMARY</div><p>${esc(i.summary)}</p>
      <div class="mini-label">MISSING DETAILS</div><p>${i.empty ? 'Nothing given. ' : ''}${esc(i.missing.join(', ')) || (i.empty ? '' : 'None found by the check.')}</p>
      ${i.group === 'closed' ? '' : '<button class="primary" id="ask">Ask reporter for missing details</button><p id="askResult"></p>'}
      <p><a href="${esc(i.url)}" target="_blank" rel="noopener noreferrer">Open on GitHub</a></p><div id="issue-research"></div>`;
    if ($('ask')) $('ask').onclick = async () => {
      $('ask').disabled = true; $('askResult').textContent = 'Working…';
      try { $('askResult').textContent = (await api(`/api/issues/${id}/ask`, {method:'POST'})).outcome; }
      catch (e) { $('askResult').textContent = e.message; }
      $('ask').disabled = false;
    };
    $('modal').classList.add('show');
    window.renderIssueResearch?.(i.id, $('issue-research'));
  } catch (e) { alert(e.message); }
}
function closeModal() { $('modal').classList.remove('show'); }
let toastTimer;
const toast = document.createElement('div');
toast.className = 'feedback-toast'; toast.setAttribute('role','status'); toast.setAttribute('aria-live','polite'); toast.hidden = true; document.body.appendChild(toast);
function notify(message, error=false) { clearTimeout(toastTimer); toast.textContent = message; toast.dataset.error = String(error); toast.hidden = false; toastTimer = setTimeout(() => { toast.hidden = true; }, 4000); }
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
async function boot() {
  const s = await api('/api/status');
  const view = !s.user ? 'landing' : s.repos.length ? 'dash' : 'setup';
  for (const v of ['landing','setup','dash']) $(v).hidden = v !== view;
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
if (!matchMedia('(prefers-reduced-motion: reduce)').matches)
  addEventListener('scroll', () => document.querySelectorAll('[data-speed]').forEach(el => el.style.translate = `0 ${scrollY * el.dataset.speed}px`), {passive:true});
boot(); setInterval(boot, 15000);
