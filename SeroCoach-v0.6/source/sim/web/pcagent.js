// Sero Coach simulator: background computer / phone tasks (sim/pc_agent.py). Self-contained module (one <script type=module> line).
//  - HUD chip while a task runs: device, goal, step, live thumbnail, Stop; when the task asks something: Yes / No buttons
//  - questions and results are spoken through the normal turn renderer: SeroSim.turn({text: 'PCTASK <id>'})
//  - Settings: "Let mentors use this PC" (off by default), Android device serial, iPhone WebDriverAgent URL
const $ = id => document.getElementById(id);
const api = async (path, body) => {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  return r.json().catch(() => ({}));
};
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ICON = { pc: '\u{1F5A5}', android: '\u{1F4F1}', ios: '\u{1F4F1}', phonelink: '\u{1F4F1}' };

const css = document.createElement('style');
css.textContent = `
#pcChip{position:absolute;right:18px;top:120px;z-index:30;width:300px;background:rgba(14,18,24,.86);border:1px solid rgba(198,163,92,.55);
  border-radius:14px;padding:10px 12px;color:#eee;font:13px/1.35 system-ui,sans-serif;display:none;backdrop-filter:blur(6px)}
#pcChip.on{display:block}
#pcChip .hd{display:flex;gap:8px;align-items:center;font-weight:600;color:#C6A35C}
#pcChip .hd .st{margin-left:auto;font-weight:500;color:#aaa;font-size:12px}
#pcChip .goal{margin:6px 0;color:#ddd}
#pcChip img{width:100%;border-radius:8px;display:block;margin:6px 0;opacity:.9}
#pcChip .log{color:#9aa;font-size:11.5px;max-height:3.6em;overflow:hidden}
#pcChip .q{margin:8px 0 6px;color:#fff;font-weight:600}
#pcChip .row{display:flex;gap:6px;margin-top:6px}
#pcChip button{flex:1;border:0;border-radius:8px;padding:6px 8px;font-weight:600;cursor:pointer;background:#2b3340;color:#eee}
#pcChip button.yes{background:#3b7d4f}#pcChip button.stop{background:#7d3b3b}
body.dly-driving #pcChip{display:none}`;
document.head.appendChild(css);

const view = $('view') || document.body;
const chip = document.createElement('div'); chip.id = 'pcChip'; view.appendChild(chip);
const P = { state: null, delivering: new Set(), shownDone: null };
window.SeroPC = P;

function render() {
  const st = P.state; const t = st && st.current;
  const last = st && st.tasks && st.tasks[0];
  const recent = !t && last && last.finished && (Date.now() / 1000 - last.finished < 20) ? last : null;   // show the result briefly
  const x = t || recent;
  chip.classList.toggle('on', !!x);
  if (!x) return;
  const stTxt = { running: 'working · step ' + x.steps, waiting: 'needs you', done: 'done', failed: 'failed', stopped: 'stopped' }[x.state] || x.state;
  chip.innerHTML = `<div class="hd"><span>${ICON[x.device] || ''}</span><span>${x.device === 'pc' ? 'On this PC' : x.device === 'ios' ? 'On the iPhone' : 'On the phone'}</span><span class="st">${esc(stTxt)}</span></div>` +
    `<div class="goal">${esc(x.goal)}</div>` + (x.thumb ? `<img src="${x.thumb}" alt="">` : '') +
    (x.state === 'waiting' ? `<div class="q">${esc(x.question)}</div><div class="row"><button class="yes">Yes</button><button class="no">No</button></div>` :
      x.summary ? `<div class="q">${esc(x.summary)}</div>` : `<div class="log">${(x.log || []).slice(-2).map(esc).join('<br>')}</div>`) +
    (t ? `<div class="row"><button class="stop">Stop</button></div>` : '');
  const b = (c, f) => { const e = chip.querySelector(c); if (e) e.onclick = f; };
  b('.stop', async () => { P.state = await api('pc', { stop: true }); render(); });
  b('.yes', async () => { P.state = await api('pc', { answer: 'yes' }); render(); });
  b('.no', async () => { P.state = await api('pc', { answer: 'no, do not do that' }); render(); });
}

// questions + results are spoken once, as device turns, when the coach is free
function deliver() {
  const S = window.SeroSim; const st = P.state; if (!S || !S.turn || !st) return;
  for (const t of st.tasks || []) {
    if (t.state === 'running' || t.announced === t.state) continue;
    const key = t.id + ':' + t.state + ':' + (t.question || '');
    if (P.delivering.has(key)) continue;
    P.delivering.add(key);
    const go = () => { if (S.busy || S.listening) return setTimeout(go, 400); S.turn({ text: 'PCTASK ' + t.id }); };
    go();
  }
}
async function poll() {
  try { P.state = await api('pc'); render(); deliver(); } catch (e) { /* server restarting */ }
}
setInterval(poll, 1500); poll();

// ---- settings
function settingsUI() {
  const anchor = [...document.querySelectorAll('.sect')].find(e => /On-device perception/.test(e.textContent));
  if (!anchor || $('sPcControl')) return;
  const brainBox = document.createElement('div');
  brainBox.innerHTML = `<div class="sect">Claude (AI brain)</div>
    <div class="f"><span>Anthropic API key</span><input id="sApiKey" type="password" autocomplete="off" placeholder="sk-ant-..."></div>
    <div class="f"><span>Fast replies</span><select id="sFast"><option value="on">On (Claude fast mode: quicker, 2x token price)</option><option value="off">Off (standard speed)</option></select></div>
    <div class="muted" id="sBrainState">Answers come from Claude; the free on-device model only answers when Claude can't be reached.</div>`;
  anchor.parentNode.insertBefore(brainBox, anchor);
  const box = document.createElement('div');
  box.innerHTML = `<div class="sect">Computer &amp; phone tasks</div>
    <div class="f"><span>Let mentors use this PC</span><select id="sPcControl"><option value="off">Off</option><option value="on">On (mouse + keyboard, asks before sending, buying or deleting)</option></select></div>
    <div class="f"><span>Android phone (adb serial)</span><input id="sAndroid" placeholder="empty = the only connected phone"></div>
    <div class="f"><span>iPhone (WebDriverAgent URL)</span><input id="sIosWda" placeholder="http://127.0.0.1:8100"></div>
    <div class="muted">Ask a mentor, e.g. "open my calendar on the computer and tell me what's on Friday". The task runs in the background and
    screenshots go to the AI to see the screen. Move the mouse or say "stop" to pause or stop it; push the mouse into the top-left corner to stop at once.
    Android: turn on USB debugging and allow this PC. iPhone: WebDriverAgent must be installed once from a Mac with Xcode.</div>`;
  anchor.parentNode.insertBefore(box, anchor);
  const brainState = s => {
    $('sBrainState').textContent = !s.api_key_set ? 'No key yet: answers come from the free on-device model. Paste a key to use Claude.'
      : s.claude_down ? 'Claude is not reachable right now: the on-device model is answering until it is back.'
      : 'Claude answers; the free on-device model only steps in when Claude can’t be reached.';
    $('sApiKey').placeholder = s.api_key_set ? 'saved (type a new key to replace, or clear to remove)' : 'sk-ant-...';
  };
  api('settings').then(s => {
    $('sPcControl').value = s.pc_control ? 'on' : 'off'; $('sAndroid').value = s.android_serial || ''; $('sIosWda').value = s.ios_wda_url || '';
    $('sFast').value = s.fast_mode === false ? 'off' : 'on'; brainState(s);
  });
  $('sFast').onchange = () => api('settings', { fast_mode: $('sFast').value === 'on' }).then(brainState);
  $('sApiKey').onchange = async () => {
    const s = await api('settings', { api_key: $('sApiKey').value.trim() });
    $('sApiKey').value = ''; if (s.error) $('sBrainState').textContent = s.error; else brainState(s);
  };
  const save = () => api('settings', { pc_control: $('sPcControl').value === 'on', android_serial: $('sAndroid').value.trim(), ios_wda_url: $('sIosWda').value.trim() });
  ['sPcControl', 'sAndroid', 'sIosWda'].forEach(id => $(id).onchange = save);
}
settingsUI(); setTimeout(settingsUI, 1500);
