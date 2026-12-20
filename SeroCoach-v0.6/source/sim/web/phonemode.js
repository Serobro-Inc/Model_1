// Sero Coach simulator: v0.6 "phone mode" - the phone screen mirrored into the HUD (Sero Phone Link companion app, proxied
// by the server at /api/phonelink/stream.mjpg so the pairing code never reaches the page) and the phone agent.
//  - "📱 Phone" button (bottom left of the view) toggles the mirror; it also opens by itself while a phone task runs
//  - red frame + "AGENT CONTROLLING PHONE" while the agent works, its question in amber (answer with the chip's Yes / No,
//    or by voice through the mentor); the task box sends a goal straight to the agent
//  - voice: ask the mentor "on my phone, open WhatsApp ..." -> pc_task device phonelink (sim/brain.py)
//  - Settings: phone address + pairing code (shown in the Sero Phone Link app)
// Without a phone, start the server with SERO_PC_DRYRUN=1: a demo phone and a scripted agent (nothing real is touched).
const $ = id => document.getElementById(id);
const api = async (path, body) => {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  return r.json().catch(() => ({}));
};
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const css = document.createElement('style');
css.textContent = `
#phoneBtn{position:absolute;left:18px;bottom:18px;z-index:31;border:1px solid rgba(198,163,92,.6);background:rgba(14,18,24,.85);color:#C6A35C;
  border-radius:18px;padding:6px 12px;font:600 13px system-ui,sans-serif;cursor:pointer}
#phoneBtn.on{background:#C6A35C;color:#111}
#phonePanel{position:absolute;left:50%;top:7%;transform:translateX(-50%);z-index:29;display:none;flex-direction:column;align-items:center;gap:6px}
#phonePanel.on{display:flex}
#phonePanel .frame{height:72vh;aspect-ratio:9/19.5;border:1px solid rgba(140,240,201,.45);border-radius:16px;padding:3px;background:#000;
  display:flex;align-items:center;justify-content:center;overflow:hidden}
#phonePanel.ctl .frame{border:3px solid #ff3b3b}
#phonePanel img{max-width:100%;max-height:100%;border-radius:12px;display:block}
#phonePanel .msg{color:#cfd;font:13px system-ui,sans-serif;text-align:center;padding:12px}
#phonePanel .banner{display:none;color:#ff3b3b;font:700 12px ui-monospace,monospace;letter-spacing:2px}
#phonePanel.ctl .banner{display:block}
#phonePanel .q{color:#FFB703;font:600 14px system-ui,sans-serif;max-width:420px;text-align:center}
#phonePanel form{display:flex;gap:6px;width:min(420px,80vw)}
#phonePanel input{flex:1;border-radius:8px;border:1px solid #445;background:#111820;color:#eee;padding:6px 8px}
#phonePanel button{border:0;border-radius:8px;padding:6px 10px;font-weight:600;background:#2b3340;color:#eee;cursor:pointer}
body.dly-driving #phonePanel, body.dly-driving #phoneBtn{display:none}`;
document.head.appendChild(css);

const view = $('view') || document.body;
const btn = document.createElement('button'); btn.id = 'phoneBtn'; btn.textContent = '\u{1F4F1} Phone'; view.appendChild(btn);
const panel = document.createElement('div'); panel.id = 'phonePanel';
panel.innerHTML = `<div class="banner">● AGENT CONTROLLING PHONE · SAY "STOP"</div>
  <div class="frame"><div class="msg">Connecting to your phone…</div></div>
  <div class="q"></div>
  <form><input placeholder="Tell the phone agent, e.g. open WhatsApp and read my last message"><button>Go</button></form>`;
view.appendChild(panel);
const P = { on: false, auto: false, img: null };
window.SeroPhone = P;

function open(on, auto = false) {
  if (P.on === on) return;
  P.on = on; P.auto = on && auto;
  btn.classList.toggle('on', on); panel.classList.toggle('on', on);
  const frame = panel.querySelector('.frame');
  if (!on) { frame.innerHTML = '<div class="msg">Connecting to your phone…</div>'; P.img = null; return; }
  api('phonelink/info').then(i => {
    if (!P.on) return;
    if (!i.configured) { frame.innerHTML = '<div class="msg">No phone linked.<br>Settings &gt; Phone link: enter the address and pairing code shown in the Sero Phone Link app.</div>'; return; }
    if (i.error) { frame.innerHTML = `<div class="msg">${esc(i.error)}</div>`; return; }
    const img = document.createElement('img'); img.alt = 'phone screen';
    img.onerror = () => { if (P.on) frame.innerHTML = '<div class="msg">The mirror stopped. Is screen sharing on in Sero Phone Link?</div>'; };
    img.src = './api/phonelink/stream.mjpg?t=' + Date.now();
    frame.innerHTML = ''; frame.appendChild(img); P.img = img;
  });
}
btn.onclick = () => open(!P.on);
panel.querySelector('form').onsubmit = async e => {
  e.preventDefault();
  const inp = panel.querySelector('input'); const goal = inp.value.trim(); if (!goal) return;
  const r = await api('pc', { start: goal, device: 'phonelink' });
  if (r.error) panel.querySelector('.q').textContent = r.error; else inp.value = '';
};

function sync() {
  const st = window.SeroPC && window.SeroPC.state; const t = st && st.current;
  const phoneTask = t && t.device === 'phonelink';
  if (phoneTask && !P.on) open(true, true);
  if (!phoneTask && P.auto && P.on) {                     // opened by a task: close a while after it ends
    const last = st && st.tasks && st.tasks[0];
    if (!last || !last.finished || Date.now() / 1000 - last.finished > 20) open(false);
  }
  panel.classList.toggle('ctl', !!phoneTask);
  panel.querySelector('.q').textContent = phoneTask && t.state === 'waiting' ? '? ' + (t.question || '') + '  (yes / no / stop)' : '';
}
setInterval(sync, 700);

// ---- settings: phone address + pairing code
function settingsUI() {
  const anchor = [...document.querySelectorAll('.sect')].find(e => /Computer &(amp;)? phone tasks|Computer & phone tasks/.test(e.textContent));
  if (!anchor || $('sPhoneUrl')) return;
  const box = document.createElement('div');
  box.innerHTML = `<div class="sect">Phone link (mirror + phone agent)</div>
    <div class="f"><span>Phone address</span><input id="sPhoneUrl" placeholder="https://192.168.1.30:8791"></div>
    <div class="f"><span>Pairing code</span><input id="sPhoneCode" type="password" autocomplete="off" placeholder="XXXX-XXXX-XXXX-XXXX"></div>
    <div class="muted">Install Sero Phone Link on the phone (apk folder), turn on its accessibility service and tap Start link: it shows both values.
    The phone appears with the 📱 Phone button; ask the mentor "on my phone, ..." or type a goal under the mirror. The agent asks before
    sending, paying or deleting; say "stop" or press Stop to end it. No "Let mentors use this PC" needed: the phone app holds the consent.</div>`;
  anchor.parentNode.insertBefore(box, anchor);
  api('settings').then(s => {
    $('sPhoneUrl').value = s.phonelink_url || '';
    $('sPhoneCode').placeholder = s.phonelink_code_set ? 'saved (type a new code to replace)' : 'XXXX-XXXX-XXXX-XXXX';
  });
  $('sPhoneUrl').onchange = () => api('settings', { phonelink_url: $('sPhoneUrl').value.trim().replace(/\/+$/, '') });
  $('sPhoneCode').onchange = async () => {
    const s = await api('settings', { phonelink_code: $('sPhoneCode').value.trim().toUpperCase() });
    $('sPhoneCode').value = ''; $('sPhoneCode').placeholder = s.phonelink_code_set ? 'saved (type a new code to replace)' : 'XXXX-XXXX-XXXX-XXXX';
  };
}
settingsUI(); setTimeout(settingsUI, 2500);
