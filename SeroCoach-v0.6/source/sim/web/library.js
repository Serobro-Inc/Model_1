// Sero Coach - reference library + answer speed (Settings > Answers & reference books), and the offline-mode banner.
// Books are parsed on this PC by the server (/api/library); only matching passages ever reach the model.
const $ = id => document.getElementById(id);
const api = (p, body) => fetch('./api/' + p, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {})
  .then(r => r.json().then(j => { if (!r.ok) throw new Error(j.error || r.status); return j; }));
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function renderBooks(books) {
  const el = $('libBooks'); if (!el) return;
  if (!books || !books.length) { el.textContent = 'No books yet.'; return; }
  el.innerHTML = books.map(b => `<div style="display:flex;gap:8px;align-items:center">📘 <b>${esc(b.title)}</b> <span>${b.pages} pages</span>` +
    `<button class="btn" data-rm="${esc(b.id)}" style="padding:2px 8px;margin-left:auto">Remove</button></div>`).join('');
  el.querySelectorAll('[data-rm]').forEach(btn => btn.onclick = async () => {
    if (!confirm('Remove this book from the library?')) return;
    try { renderBooks((await api('library', { remove: btn.dataset.rm })).books); } catch (e) { el.textContent = 'Could not remove: ' + e.message; }
  });
}

async function init() {
  try { renderBooks((await api('library')).books); } catch (e) { /* server offline */ }
  try {
    const s = await api('settings');
    if ($('sEffort')) $('sEffort').value = s.effort || 'low';
    if ($('sLibrary')) $('sLibrary').value = s.library === false ? 'off' : 'on';
  } catch (e) { /* offline */ }
  try { const i = await api('info'); if (i.mock && $('offlineBanner')) $('offlineBanner').style.display = 'block'; } catch (e) { /* offline */ }
  const save = () => api('settings', { effort: $('sEffort').value, library: $('sLibrary').value !== 'off' }).catch(() => {});
  if ($('sEffort')) $('sEffort').onchange = save;
  if ($('sLibrary')) $('sLibrary').onchange = save;
  const f = $('libFile');
  if (f) f.onchange = async () => {
    const file = f.files && f.files[0]; if (!file) return;
    $('libBooks').textContent = 'Reading ' + file.name + ' ...';
    try {
      const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(file); });
      const out = await api('library', { add: { name: file.name, data } });
      renderBooks(out.books);
    } catch (e) { $('libBooks').textContent = 'Could not add the book: ' + e.message; }
    f.value = '';
  };
}
init();
window.SeroLibrary = { refresh: () => api('library').then(r => renderBooks(r.books)) };
