// Sero Coach simulator: v0.6 "partner mode" - a non-explicit (PG-13) romantic companion persona for ONE chosen mentor.
//  - Settings > Partner mode: ON by default and never switched off automatically (only by the user in Settings). No age
//    question is asked (partner_age_confirmed defaults to true in this build); if the user says they are under 18, the server
//    drops the romance for that session. The user picks which mentor is the partner (default NOVA).
//  - The prompt layer lives in sim/brain.py (PARTNER_PROMPT): affection, date-night role-play, real-life romance coaching,
//    healthy-use rules and the explicit-content guard. Other mentors stay normal coaches. sim/safety.py still runs first.
//  - Body language: turns from the partner may carry mascot.motion (dance_salsa, dance_waltz, wave_hello, ...); app.js calls
//    window.SeroPartner.motion() and this plays it through the lifelike mentor's perform() (pre-rendered ex_ clip when there is one).
//  - Say or type "let's go on a date" to start a date; the 💞 Date button does the same.
const $ = id => document.getElementById(id);
const api = async (path, body) => {
  const r = await fetch('./api/' + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  return r.json().catch(() => ({}));
};
const MENTORS = [['nova', 'NOVA'], ['kade', 'KADE'], ['hale', 'HALE'], ['sage', 'SAGE'], ['vessa', 'VESSA']];
// motion id -> words lifelike perform() understands (lifelike/motions.js keywords)
const MOTION_WORDS = { dance_salsa: 'salsa', dance_waltz: 'waltz', dance_disco: 'disco', dance_hiphop: 'hip hop', wave_hello: 'say hello',
  wave_bye: 'say goodbye', bow: 'bow', laugh: 'laugh', selfie: 'selfie', take_photo: 'take a photo' };
const P = { settings: {}, busyUntil: 0 };
window.SeroPartner = P;

P.active = () => !!(P.settings.partner_mode && P.settings.partner_age_confirmed && P.settings.partner_mentor);
P.motion = (id, coach) => {
  if (!P.active() || coach !== P.settings.partner_mentor || !MOTION_WORDS[id]) return;
  if (document.body.classList.contains('dly-driving') || performance.now() < P.busyUntil) return;
  const c = window.SeroCompanion; if (!c || !c.perform) return;
  P.busyUntil = performance.now() + 4000;
  // the partner is the guest only when it is not the main mentor and a guest is actually on stage (any guest used to get the
  // motion, e.g. KADE walking out while partner NOVA, the main mentor, replied)
  let who = 'main';
  try { const S = window.SeroSim, st = c.stage, isMain = S && S.isMainMentor && S.isMainMentor(coach);
    if (!isMain && st && st.coach && !st.coach.leaving) who = 'coach'; } catch (e) { /* main */ }
  setTimeout(() => { try { c.perform(MOTION_WORDS[id], who); } catch (e) { console.warn('partner motion', e); } }, 600);
};

// ---- 💞 Date quick button (only while partner mode is on)
const css = document.createElement('style');
css.textContent = `#partnerBtn{position:absolute;left:110px;bottom:18px;z-index:31;border:1px solid rgba(240,140,170,.6);background:rgba(14,18,24,.85);
  color:#f3a6bf;border-radius:18px;padding:6px 12px;font:600 13px system-ui,sans-serif;cursor:pointer;display:none}
#partnerBtn.on{display:block} body.dly-driving #partnerBtn{display:none}`;
document.head.appendChild(css);
const btn = document.createElement('button'); btn.id = 'partnerBtn'; btn.textContent = '\u{1F49E} Date';
btn.title = 'Start an imagined date with your partner mentor';
($('view') || document.body).appendChild(btn);
btn.onclick = () => { if (window.SeroSim && window.SeroSim.turn) window.SeroSim.turn({ text: "Let's go on a date" }); };
function refresh() { btn.classList.toggle('on', P.active()); }

// ---- settings
function settingsUI() {
  const anchor = [...document.querySelectorAll('#pSettings .sect')].find(e => /^About$/.test(e.textContent.trim()));
  if (!anchor || $('sPartner')) return;
  const box = document.createElement('div');
  box.innerHTML = `<div class="sect">Partner mode</div>
    <div class="f"><span>Partner mode</span><label><input type="checkbox" id="sPartner"> one mentor becomes an affectionate romantic companion</label></div>
    <div class="f"><span>Partner</span><select id="sPartnerMentor">${MENTORS.map(([id, n]) => `<option value="${id}">${n}</option>`).join('')}</select></div>
    <div class="muted">Off by default. Your partner is warm and flirty, sends sweet good-morning and good-night messages, goes on imagined
    dates with you ("let's go on a date": dinner, beach walk, dancing, stargazing) and helps you with real dating: flirting practice,
    asking someone out, date plans and gift ideas. Always PG-13: no explicit content, ever. Your partner is happy for you when you spend
    time with real people. The other mentors stay your coaches, and the safety rules always come first.</div>
    <div class="muted" id="sPartnerMsg"></div>`;
  anchor.parentNode.insertBefore(box, anchor);
  const msg = t => { $('sPartnerMsg').textContent = t || ''; };
  const show = s => {
    P.settings = s || {}; $('sPartner').checked = !!P.settings.partner_mode;
    $('sPartnerMentor').value = P.settings.partner_mentor || 'nova'; refresh();
  };
  api('settings').then(show).catch(() => {});   // offline: no unhandled rejection
  $('sPartner').onchange = async () => {
    const on = $('sPartner').checked, body = { partner_mode: on };
    if (on) body.partner_mentor = $('sPartnerMentor').value;
    const s = await api('settings', body).catch(e => ({ error: 'Server offline: ' + (e && e.message || e), offline: true }));
    if (!s.offline) show(s); else $('sPartner').checked = !!P.settings.partner_mode; msg(s.error || (s.partner_mode ? 'Partner mode on. Say "let\'s go on a date" any time.' : 'Partner mode off.'));
  };
  $('sPartnerMentor').onchange = async () => { try { show(await api('settings', { partner_mentor: $('sPartnerMentor').value })); } catch (e) { msg('Server offline.'); } };
}
settingsUI(); setTimeout(settingsUI, 2500);
api('settings').then(s => { P.settings = s || {}; refresh(); }).catch(() => {});
