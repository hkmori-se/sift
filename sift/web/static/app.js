"use strict";
/* Sift control panel. Plain JS, no build step.
   Every UI string goes through t() with English text; translations live in /i18n/<lang>.js. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ================================================================ i18n */
const LOCALES = window.SIFT_LOCALES || {};
let LANG = "en";
const loc = () => LOCALES[LANG] || LOCALES.en;
function t(key, params) {
  let s = (loc().strings || {})[key] ?? key;
  if (params) s = s.replace(/\{(\w+)\}/g, (_, k) => (params[k] ?? ""));
  return loc().fix ? loc().fix(s) : s;
}
const UNIT_MIN = { min: 1, hour: 60, day: 1440, week: 10080 };
function splitInterval(m) {
  if (m % 10080 === 0) return { n: m / 10080, unit: "week" };
  if (m % 1440 === 0) return { n: m / 1440, unit: "day" };
  if (m % 60 === 0) return { n: m / 60, unit: "hour" };
  return { n: m, unit: "min" };
}
const every = (m) => { const { n, unit } = splitInterval(m); return loc().every(n, unit); };
const amount = (m) => { const { n, unit } = splitInterval(m); return loc().amount(n, unit); };
const dayNames = () => [...Array(7)].map((_, i) =>
  new Date(Date.UTC(2024, 0, 1 + i)).toLocaleDateString(loc().code, { weekday: "short", timeZone: "UTC" }).replace(".", ""));

const WEIGHTS = () => [[0.5, t("Low")], [1, t("Normal")], [2, t("High")], [3, t("Top")]];
const AI_LANGS = ["English", "Русский", "Українська", "Deutsch", "Español", "Français", "Italiano", "Polski", "Português", "Türkçe", "Nederlands", "Čeština", "Slovenčina", "Hrvatski", "Svenska", "Dansk", "Norsk", "Suomi", "Română", "Magyar", "Ελληνικά", "Български", "Қазақша", "O‘zbekcha"];
const TZS = ["UTC", "Europe/London", "Europe/Berlin", "Europe/Paris", "Europe/Madrid", "Europe/Rome", "Europe/Warsaw",
  "Europe/Prague", "Europe/Kyiv", "Europe/Minsk", "Europe/Riga", "Europe/Vilnius", "Europe/Tallinn", "Europe/Istanbul",
  "Europe/Kaliningrad", "Europe/Moscow", "Europe/Samara", "Asia/Yekaterinburg", "Asia/Omsk", "Asia/Novosibirsk",
  "Asia/Krasnoyarsk", "Asia/Irkutsk", "Asia/Yakutsk", "Asia/Vladivostok", "Asia/Almaty", "Asia/Tashkent", "Asia/Tbilisi",
  "Asia/Yerevan", "Asia/Baku", "Asia/Dubai", "Asia/Kolkata", "Asia/Bangkok", "Asia/Singapore", "Asia/Tokyo",
  "Australia/Sydney", "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles", "America/Sao_Paulo"];
/* every time zone the browser knows (~400), each with its current UTC offset for searching */
let _zones = null;
function zoneOptions() {
  if (!_zones) {
    let list = TZS;
    try { list = Intl.supportedValuesOf("timeZone"); } catch { /* older browsers: the short list */ }
    if (!list.includes("UTC")) list = ["UTC", ...list];
    const now = new Date();
    _zones = list.map((z) => {
      let off = "";
      try { off = new Intl.DateTimeFormat("en-US", { timeZone: z, timeZoneName: "shortOffset" }).formatToParts(now).find((x) => x.type === "timeZoneName").value; }
      catch { /* unknown to this browser */ }
      const city = z.split("/").pop().replace(/_/g, " ");
      return `<option value="${esc(z)}" label="${esc(`${city} — ${off.replace("GMT", "UTC")}`)}"></option>`;
    }).join("");
  }
  return _zones;
}
const INTERVAL_PRESETS = [30, 60, 120, 180, 360, 720, 1440, 2880, 4320, 10080, 20160];
const ACCENTS = ["#c98a12", "#2f6fbd", "#3f7350", "#c2416b", "#7255c7", "#1f8a8a", "#d4562b", "#5b6472"];

const S = { state: null, chats: null, defaults: null };
let editor = null;

/* ================================================================ network */
/* The panel session lives in this browser's storage for this exact address and port and goes
   in a header — never in a cookie, which browsers would also send to other ports of 127.0.0.1. */
const SESSION_KEY = "sift-session";
function session() { try { return localStorage.getItem(SESSION_KEY) || ""; } catch { return ""; } }
function setSession(s) { try { if (s) localStorage.setItem(SESSION_KEY, s); else localStorage.removeItem(SESSION_KEY); } catch { /* ignore */ } }
function authHeaders() { return { "X-Sift": "1", "X-Sift-Session": session() }; }

/* Opened from data/open.html: trade the one-time code for a session, then drop it from the address. */
async function takeCode() {
  const m = location.hash.match(/^#code=([\w-]+)/);
  if (!m) return;
  history.replaceState(null, "", "/#/");
  try {
    const r = await fetch("/api/session", { method: "POST", headers: { "X-Sift": "1", "Content-Type": "application/json" },
      body: JSON.stringify({ code: m[1] }) });
    if (r.ok) setSession((await r.json()).session);
  } catch { /* the panel shows the sign-in screen */ }
}

/* Pictures from /media need the session too: fetch them and show a local copy. */
const mediaCache = {};
async function mediaURL(path) {
  if (mediaCache[path]) return mediaCache[path];
  const r = await fetch(path, { headers: authHeaders() });
  if (!r.ok) return "";
  mediaCache[path] = URL.createObjectURL(await r.blob());
  return mediaCache[path];
}
function fillMedia(root = document) {
  $$("img[data-media]", root).forEach(async (img) => { if (!fillMediaOnce(img)) return; const u = await mediaURL(img.dataset.media); if (u) img.src = u; });
  $$("[data-media-bg]", root).forEach(async (el) => { if (!fillMediaOnce(el)) return; const u = await mediaURL(el.dataset.mediaBg); if (u) el.style.backgroundImage = `url("${u}")`; });
}

new MutationObserver(() => fillMedia()).observe(document.body, { childList: true, subtree: true });
function fillMediaOnce(el) { return !el.dataset.filled && (el.dataset.filled = "1"); }

async function api(method, path, body, raw) {
  const opt = { method, headers: authHeaders() };
  if (raw) opt.body = raw;
  else if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const r = await fetch("/api" + path, opt);
  let data = null;
  try { data = await r.json(); } catch { /* empty */ }
  if (r.status === 401 && path !== "/login") { showLogin(data?.template); throw new Error("auth"); }
  if (!r.ok) throw new Error(data?.template ? t(data.template, data.params) : (data?.error || t("Error {code}", { code: r.status })));
  return data;
}

function toast(msg, bad = false) {
  const el = document.createElement("div");
  el.className = "toast" + (bad ? " bad" : "");
  el.textContent = msg;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), bad ? 7000 : 3500);
}

async function busy(btn, fn) {
  btn && btn.classList.add("busy");
  try { return await fn(); }
  catch (e) { if (e.message !== "auth") toast(e.message, true); }
  finally { btn && btn.classList.remove("busy"); }
}

function debounce(fn, ms) {
  let id;
  return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); };
}

/* ================================================================ time */
const tzName = () => S.state?.settings.general.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone;

function nowIn(tz) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: tz, hour: "2-digit", minute: "2-digit", weekday: "short", hourCycle: "h23",
  }).formatToParts(new Date()).map((x) => [x.type, x.value]));
  return { minutes: +p.hour * 60 + +p.minute, weekday: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(p.weekday) };
}

function fmtTs(ts, tz = tzName()) {
  if (!ts) return "—";
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  return d.toLocaleString(loc().code, { timeZone: tz, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}

function relDay(iso, tz) {
  if (!iso) return t("not scheduled");
  const d = new Date(iso);
  const key = (x) => x.toLocaleDateString("en-CA", { timeZone: tz });
  const time = d.toLocaleTimeString(loc().code, { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  if (key(d) === key(new Date())) return t("today at {time}", { time });
  if (key(d) === key(new Date(Date.now() + 86400000))) return t("tomorrow at {time}", { time });
  return t("{date} at {time}", { date: d.toLocaleDateString(loc().code, { timeZone: tz, weekday: "short", day: "numeric", month: "short" }), time });
}

function daysLabel(days) {
  const s = [...days].sort().join(",");
  if (s === "0,1,2,3,4,5,6") return t("every day");
  if (s === "0,1,2,3,4") return t("on weekdays");
  if (s === "5,6") return t("on weekends");
  if (!days.length) return t("no days selected");
  const n = dayNames();
  return days.map((d) => n[d]).join(", ");
}

function periodLabel(h) {
  return amount(h * 60);
}

function scheduleLabel(d) {
  if (d.schedule_mode !== "times") {
    let s = every(d.interval_minutes);
    if (d.interval_minutes < 1440) {
      if (d.days.length < 7) s += ", " + daysLabel(d.days);
      if (d.quiet_enabled) s += ", " + t("quiet {a}–{b}", { a: d.quiet_from, b: d.quiet_to });
    } else if (d.start) {
      s += ", " + t("at {time}", { time: d.start.slice(11, 16) });
    }
    return s;
  }
  return `${d.times.join(", ")}, ${daysLabel(d.days)}`;
}

/* Day strip with delivery marks */
function dayStrip(marks, tz) {
  const now = nowIn(tz);
  const pos = (m) => `${(m / 1440) * 100}%`;
  const items = marks.map((m) => {
    const [h, mi] = m.time.split(":").map(Number);
    return `<div class="mark${m.off ? " off" : ""}" style="left:${pos(h * 60 + mi)}" title="${esc(m.time + (m.label ? " — " + m.label : ""))}">
      <i></i><span>${esc(m.time)}<em> ${esc(m.label || "")}</em></span></div>`;
  }).join("");
  const hours = [0, 3, 6, 9, 12, 15, 18, 21, 24].map((h) => `<span>${String(h).padStart(2, "0")}:00</span>`).join("");
  // crowded schedules: drop names when marks are close, keep only dots when very close
  const mins = marks.map((m) => { const [h, mi] = m.time.split(":").map(Number); return h * 60 + mi; }).sort((a, b) => a - b);
  const gap = mins.slice(1).reduce((g, m, i) => Math.min(g, m - mins[i]), 1440);
  const cls = gap < 75 ? " dense" : gap < 200 ? " compact" : "";
  return `<div class="day${cls}" aria-label="${esc(t("Today's deliveries"))}">
    <div class="track">${items}<div class="now" data-label="${esc(t("now"))}" style="left:${pos(now.minutes)}"></div></div>
    <div class="hours">${hours}</div></div>`;
}

/* ================================================================ appearance */
function resolvedTheme(theme) {
  return theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
}

/* fonts installed with the system — nothing is downloaded; each list falls back to the next font */
const FONT_STACKS = {
  default: null,
  system: 'system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, "Noto Sans", sans-serif',
  serif: 'Georgia, Charter, "Iowan Old Style", "PT Serif", "Noto Serif", "Times New Roman", serif',
  readable: 'Verdana, "DejaVu Sans", "Bitstream Vera Sans", Tahoma, Geneva, sans-serif',
  rounded: 'ui-rounded, "SF Pro Rounded", "Nunito", "Varela Round", "Comfortaa", "Arial Rounded MT Bold", system-ui, sans-serif',
  mono: 'ui-monospace, "Cascadia Code", "JetBrains Mono", "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace',
};
function fontStack(a) {
  if (a.font === "custom" && a.font_custom) return `"${a.font_custom.replace(/["\\]/g, "")}", var(--sans-default)`;
  return FONT_STACKS[a.font] || null;
}

function applyAppearance(a) {
  const root = document.documentElement;
  const stack = fontStack(a);
  root.style.setProperty("--sans", stack || "var(--sans-default)");
  root.style.setProperty("--serif", stack || "var(--serif-default)");
  root.style.setProperty("--fs", String((a.font_size || 15) / 15));
  root.dataset.theme = resolvedTheme(a.theme);
  root.style.setProperty("--amber", a.accent || "#c98a12");
  root.style.setProperty("--bg-dim", a.bg_dim);
  root.style.setProperty("--bg-blur", `${a.bg_blur}px`);
  root.style.setProperty("--glass", a.glass);
  document.body.classList.toggle("has-bg", !!a.background);
  root.style.setProperty("--bg-url", "none");
  if (a.background) mediaURL(`/media/background?v=${a.background_version}`).then((u) => u && root.style.setProperty("--bg-url", `url("${u}")`));
  try {
    localStorage.setItem("sift-theme", a.theme); localStorage.setItem("sift-accent", a.accent);
    localStorage.setItem("sift-font", JSON.stringify({ stack, fs: (a.font_size || 15) / 15 }));
  } catch { /* ignore */ }
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => S.state && applyAppearance(S.state.settings.appearance));

async function saveSettings(patch) {
  const res = await api("PUT", "/settings", patch);
  // a password change signs everybody out; the answer brings this window a new session
  if (res.session) { setSession(res.session); delete res.session; }
  S.state.settings = res;
  return S.state.settings;
}

/* ================================================================ shell */
const ICONS = {
  today: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  digests: '<path d="M5 4h11l3 3v13H5z"/><path d="M8 10h8M8 14h8M8 18h5"/>',
  chats: '<path d="M4 5h16v11H9l-5 4z"/>',
  history: '<path d="M4 12a8 8 0 1 0 3-6.2"/><path d="M4 4v4h4"/>',
  appearance: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18c1.5 0 2-1 2-2s-1-1.5-1-2.5 1-1.5 2-1.5h2a4 4 0 0 0 4-4c0-4.4-4-8-9-8z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>',
  security: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><circle cx="12" cy="17.5" r=".6"/>',
  power: '<path d="M12 3v8"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
};
const svg = (k) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k]}</svg>`;

/* Unread digests (delivered to the panel): a number next to History and in the tab title. */
function showUnread(n) {
  S.unread = n || 0;
  const el = $("#unreadCount");
  if (el) { el.hidden = !S.unread; el.textContent = S.unread > 99 ? "99+" : S.unread; el.title = t("Unread digests: {n}", { n: S.unread }); }
  document.title = (S.unread ? `(${S.unread}) ` : "") + "Sift";
}

/* Every minute: is there a new digest in the panel? */
setInterval(async () => {
  if (!S.state) return;
  try {
    const st = await api("GET", "/state");
    const before = S.unread || 0;
    S.state.stats = st.stats;
    showUnread(st.stats.unread);
    if (st.stats.unread > before) {
      toast(t("A new digest is waiting in Sift"));
      const name = location.hash.replace(/^#\/?/, "").split("/")[0];
      if ((name === "history" || name === "") && !(editor && editor.dirty())) route(true);
    }
  } catch { /* offline or restarting */ }
}, 60000);

function renderSide() {
  const nav = [["", "today", t("Today")], ["digests", "digests", t("Digests")], ["chats", "chats", t("Chats")],
    ["history", "history", t("History")], null, ["appearance", "appearance", t("Appearance")],
    ["settings", "settings", t("Settings")], ["security", "security", t("Security")], ["help", "help", t("How it works")]];
  $("#nav").innerHTML = nav.map((n) => n ? `<a href="#/${n[0]}" data-r="${n[0]}">${svg(n[1])}${esc(n[2])}${n[0] === "history" ? '<span class="count" id="unreadCount" hidden></span>' : ""}</a>` : "<hr>").join("");
  showUnread(S.state.stats.unread);
  $("#tagline").textContent = t("a digest of your chats");

  const tg = S.state.telegram;
  let status, name, sub, initials = "?";
  if (tg.state === "ready") {
    status = "ok"; name = tg.me.name; sub = tg.me.username ? "@" + tg.me.username : t("Connected");
    initials = (tg.me.name || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  } else if (tg.state === "error") {
    status = "bad"; name = t("Telegram error"); sub = t("Open account");
  } else {
    status = "warn"; name = t("Not connected"); sub = t("Sign in to Telegram");
  }
  const img = tg.me?.avatar ? `<img data-media="/media/avatar?v=${Date.now() >> 16}" alt="">` : esc(initials);
  $("#me").innerHTML = `<span class="avatar${tg.state === "ready" ? "" : " off"}">${img}<span class="st ${status}"></span></span>
    <span class="txt"><b>${esc(name)}</b><span class="u">${esc(sub)}</span></span>`;
  $("#me").title = t("Telegram account");

  const sel = $("#langSel");
  sel.innerHTML = Object.entries(S.state.languages).map(([k, v]) => `<option value="${k}" ${k === LANG ? "selected" : ""}>${esc(v)}</option>`).join("");
  sel.onchange = async () => { await saveSettings({ general: { language: sel.value } }); setLang(sel.value); route(true); };

  const theme = S.state.settings.appearance.theme;
  const dark = resolvedTheme(theme) === "dark";
  const btn = $("#themeBtn");
  btn.innerHTML = svg(dark ? "sun" : "moon");
  btn.title = dark ? t("Light theme") : t("Dark theme");
  btn.setAttribute("aria-label", btn.title);
  btn.onclick = async () => {
    const next = dark ? "light" : "dark";
    S.state.settings.appearance.theme = next;
    applyAppearance(S.state.settings.appearance);
    renderSide();
    await saveSettings({ appearance: { theme: next } });
  };
  const stop = $("#stopBtn");
  stop.innerHTML = svg("power");
  stop.title = t("Stop Sift");
  stop.setAttribute("aria-label", stop.title);
  stop.onclick = stopProgram;
  $("#ver").textContent = `v${S.state.version}`;
  renderUpdateBanner();
}

/* ================================================================ updates */
function renderUpdateBanner() {
  const u = S.state.update;
  const box = $("#upd");
  if (!u || !u.available || u.mode === "off") { box.innerHTML = ""; box.className = ""; return; }
  box.className = "upd";
  box.innerHTML = `<b>${esc(t("Update {v} is available", { v: u.latest }))}</b>${esc(t("You have {v}", { v: u.current }))}
    <div class="row"><button class="btn small amber" id="updInstall">${esc(t("Install"))}</button><button class="btn small ghost" id="updMore">${esc(t("What's new"))}</button></div>`;
  $("#updInstall").onclick = () => updateDialog(true);
  $("#updMore").onclick = () => updateDialog(false);
}

function updateDialog(confirmFirst) {
  const u = S.state.update;
  let dlg = $("#updDlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "updDlg"; dlg.className = "modal"; document.body.append(dlg); }
  dlg.innerHTML = `<h2>${esc(t("Sift {v}", { v: u.latest }))}</h2>
    <p class="hint">${esc(t("You have {v}. Your settings, sign-in and history stay as they are.", { v: u.current }))}</p>
    <div class="notes">${esc(u.notes || t("No description for this release."))}</div>
    ${u.mode === "zip" ? `<p class="hint">${esc(t("The current version is kept in the .update-backup folder in case you want to go back."))}</p>` : ""}
    <div class="row"><button class="btn amber" id="dlgInstall">${esc(t("Install and restart"))}</button>
      <button class="btn ghost" id="dlgClose">${esc(t("Later"))}</button>
      <span class="spacer"></span>${u.url ? `<a class="hint" href="${esc(u.url)}" target="_blank" rel="noopener noreferrer">${esc(t("Open on GitHub"))}</a>` : ""}</div>`;
  $("#dlgClose").onclick = () => dlg.close();
  $("#dlgInstall").onclick = (e) => installUpdate(e.currentTarget, dlg);
  dlg.showModal();
  if (confirmFirst) $("#dlgInstall").focus();
}

async function installUpdate(btn, dlg) {
  const target = S.state.update.latest;
  await busy(btn, async () => {
    await api("POST", "/update/install");
    dlg.innerHTML = `<h2>${esc(t("Installing the update…"))}</h2><p>${esc(t("Sift restarts by itself. This page reloads when the new version is ready — usually within a minute."))}</p>`;
    const started = Date.now();
    const poll = async () => {
      try {
        const st = await fetch("/api/state", { headers: authHeaders() }).then((r) => r.json());
        if (st.version === target) { location.reload(); return; }
      } catch { /* restarting */ }
      if (Date.now() - started > 180000) {
        dlg.innerHTML = `<h2>${esc(t("Still restarting"))}</h2><p>${esc(t("The update takes longer than usual. If the panel does not come back, start the program again — the new version is already installed."))}</p><button class="btn" id="reloadBtn">${esc(t("Reload the page"))}</button>`;
        $("#reloadBtn").onclick = () => location.reload();
        return;
      }
      setTimeout(poll, 2000);
    };
    setTimeout(poll, 3000);
  });
}

async function stopProgram() {
  if (!confirm(t("Stop Sift? Digests are not collected or sent until you open it again."))) return;
  try { await api("POST", "/shutdown"); } catch (e) { if (e.message === "auth") return; }
  editor = null;
  $("#shell").style.display = "block";
  $("#shell").innerHTML = `<main class="stopped"><img src="/icons/icon.svg" width="72" height="72" alt="">
    <h1>${esc(t("Sift is stopped"))}</h1>
    <p class="lead" style="margin:0 auto">${esc(t("To start it again, open Sift from the shortcut on your desktop or in the apps menu. You can close this tab."))}</p></main>`;
}

function setLang(lang) {
  LANG = LOCALES[lang] ? lang : "en";
  document.documentElement.lang = LANG;
}

function setActiveNav(name) {
  $$("#nav a").forEach((a) => {
    const match = a.dataset.r === name || (name === "digest" && a.dataset.r === "digests");
    if (match) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  $("#me").toggleAttribute("aria-current", name === "account");
}

async function loadState() {
  S.state = await api("GET", "/state");
  setLang(S.state.settings.general.language);
  applyAppearance(S.state.settings.appearance);
  renderSide();
  if (!S.state.settings.general.timezone) {  // first visit: take the browser's time zone
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (tz) await saveSettings({ general: { timezone: tz } }).catch(() => {});
  }
  return S.state;
}

const routes = {
  "": viewToday, digests: viewDigests, digest: viewEditor, chats: viewChats, history: viewHistory,
  appearance: viewAppearance, settings: viewSettings, security: viewSecurity, help: viewHelp, account: viewAccount,
};

let lastHash = location.hash;
async function route(force) {
  if (!force && editor && editor.dirty() && location.hash !== lastHash &&
      !confirm(t("This digest has unsaved changes. Leave without saving?"))) {
    history.replaceState(null, "", lastHash);
    return;
  }
  lastHash = location.hash;
  if (!force || !editor) editor = null;
  const [name, arg] = location.hash.replace(/^#\/?/, "").split("/");
  const view = $("#view");
  try {
    await loadState();
    setActiveNav(name || "");
    editor = null;
    await (routes[name] || viewToday)(view, arg);
  } catch (e) {
    if (e.message !== "auth") view.innerHTML = `<div class="callout bad"><b>${esc(t("Could not load the page"))}</b><p>${esc(e.message)}</p></div>`;
  }
  view.focus({ preventScroll: true });
}

window.addEventListener("hashchange", () => route());
window.addEventListener("beforeunload", (e) => { if (editor && editor.dirty()) e.preventDefault(); });

function showLogin(reason) {
  $("#shell").style.display = "block";
  if (!S.state) {  // settings are not readable yet: speak the browser's language
    const guess = (navigator.language || "en").slice(0, 2).toLowerCase();
    if (LOCALES[guess]) setLang(guess);
  }
  if (reason === "Open Sift with its shortcut") {
    // opened by typing the address: the access key only comes with the shortcut
    $("#shell").innerHTML = `<main class="login"><h1>Sift</h1>
      <p class="lead">${esc(t("This window is not signed in to Sift."))}</p>
      <p>${esc(t("Open Sift with the shortcut on your desktop or in the apps menu — it signs you in by itself. This keeps other people and programs on this computer out of your panel."))}</p></main>`;
    return;
  }
  $("#shell").innerHTML = `<main class="login"><h1>Sift</h1>
    <p class="lead">${esc(t("The panel is protected by a password."))}</p>
    <form id="lf"><label class="f"><span>${esc(t("Panel password"))}</span><input type="password" id="lp" autofocus required></label>
    <button class="btn primary">${esc(t("Sign in"))}</button></form></main>`;
  $("#lf").onsubmit = async (e) => {
    e.preventDefault();
    try { setSession((await api("POST", "/login", { password: $("#lp").value })).session); location.reload(); }
    catch (err) { toast(err.message, true); }
  };
}

function needTelegram() {
  if (S.state.telegram.state === "ready") return "";
  return `<div class="callout"><b>${esc(t("Telegram is not connected yet"))}</b>
    <p>${esc(t("The program needs to sign in to your account to read channels and send digests."))}</p>
    <a class="btn primary" href="#/account">${esc(t("Connect account"))}</a></div>`;
}

/* ================================================================ Today */
async function viewToday(view) {
  const [digests, today, history] = await Promise.all([api("GET", "/digests"), api("GET", "/today"), api("GET", "/history?limit=4")]);
  const st = S.state.stats, eng = S.state.engine, tz = tzName();
  const marks = [];
  today.forEach((d) => d.times.forEach((time) => marks.push({ time, label: d.name, off: !d.enabled })));
  const active = marks.filter((m) => !m.off).length;
  const lastPoll = eng.last_poll ? t("Last collection {when}: {n} messages.", { when: fmtTs(eng.last_poll), n: eng.last_poll_count }) : t("No collection yet.");
  const ready = S.state.telegram.state === "ready";
  const notice = !S.state.settings.ui.security_notice_seen ? `
    <div class="callout" id="secNotice"><b>${esc(t("Keep your account safe"))}</b>
      <p>${esc(t("Sift works only on this computer. Never share the data folder, the telegram.session file, login codes or passwords with anyone — not even “support”. Telegram never asks for them."))}</p>
      <div class="row"><button class="btn small primary" id="gotIt">${esc(t("Got it"))}</button><a class="btn small" href="#/security">${esc(t("Security details"))}</a></div></div>` : "";

  view.innerHTML = `
    <h1>${esc(t("Today"))}</h1>
    <p class="lead">${esc(active ? t("Deliveries planned for today: {n}.", { n: active }) : t("Nothing planned for today."))} ${esc(t("Time zone: {tz}.", { tz }))}</p>
    ${notice}${needTelegram()}
    ${!digests.length && !ready ? `<p class="hint">${esc(t("New here?"))} <a href="#/help">${esc(t("Read how it works"))}</a></p>` : ""}
    ${dayStrip(marks, tz)}
    <div class="figures">
      <div><b>${st.messages_24h}</b><span>${esc(t("messages in 24 h"))}</span></div>
      <div><b>${st.tracked}</b><span>${esc(t("chats tracked"))}</span></div>
      <div><b>${st.digests}</b><span>${esc(t("digests set up"))}</span></div>
      <div><b>${st.sent_total}</b><span>${esc(t("digests sent"))}</span></div>
    </div>
    <div class="row"><h2 style="margin:0">${esc(t("Digests"))}</h2><span class="spacer"></span>
      <a class="btn" href="#/digests">${esc(t("All digests"))}</a></div>
    <div class="list" style="margin-top:12px">${digests.length ? digests.map((d) => `
      <div class="item"><div class="emoji">${esc(d.emoji || "📰")}</div>
        <div class="main"><a class="title" href="#/digest/${d.id}">${esc(d.name)}</a>
          <div class="sub">${esc(d.enabled ? t("Next: {when}", { when: relDay(d.next_run, d.timezone || tz) }) : t("Off"))}, ${esc(scheduleLabel(d))}</div></div>
        <button class="btn small" data-send="${d.id}" ${ready ? "" : "disabled"}>${esc(d.deliver_to === "panel" ? t("Build now") : t("Send now"))}</button>
      </div>`).join("") : `<div class="empty">${esc(t("No digests yet."))}<br><br><a class="btn primary" href="#/digests">${esc(t("Create the first one"))}</a></div>`}
    </div>
    <h2>${esc(t("Collecting messages"))}</h2>
    <div class="row"><span class="hint">${esc(lastPoll)}${eng.polling ? " " + esc(t("Collecting now…")) : ""}</span><span class="spacer"></span>
      <button class="btn small" id="pollNow" ${ready ? "" : "disabled"}>${esc(t("Collect now"))}</button></div>
    ${eng.last_error ? `<p class="hint" style="color:var(--rust)">${esc(t("Last error: {e}", { e: eng.last_error }))}</p>` : ""}
    ${history.length ? `<h2>${esc(t("Recently sent"))}</h2><div class="list">${history.map(histRow).join("")}</div>` : ""}`;
  wireHist(view);
  $$("[data-send]", view).forEach((b) => b.onclick = () => sendNow(b, +b.dataset.send));
  $("#pollNow").onclick = (e) => busy(e.currentTarget, async () => {
    const r = await api("POST", "/poll");
    toast(t("Messages collected: {n}", { n: r.collected }));
    route(true);
  });
  const g = $("#gotIt");
  if (g) g.onclick = async () => { await saveSettings({ ui: { security_notice_seen: true } }); $("#secNotice").remove(); };
}

async function sendNow(btn, id) {
  await busy(btn, async () => {
    const r = await api("POST", `/digests/${id}/send`);
    if (r.delivered && r.channel === "panel") { toast(t("The digest is ready — it is in History")); location.hash = "#/history/open"; return; }
    if (r.delivered) toast(r.llm_error ? t("Sent (without AI: {e})", { e: r.llm_error }) : t("Digest sent"));
    else toast(t("Not sent: {e}", { e: r.error || "?" }), true);
  });
}

/* ================================================================ Digests */
function nextWeekday(wd) { // date string of the next given weekday (0 = Mon)
  const d = new Date();
  const cur = (d.getDay() + 6) % 7;
  d.setDate(d.getDate() + ((wd - cur + 7) % 7 || 7));
  return d.toLocaleDateString("en-CA");
}
const TEMPLATES = () => [
  { title: t("Evening summary"), text: t("Every day at 21:00 — the main things of the day by topic"),
    cfg: { name: t("Evening summary"), emoji: "🌙", schedule_mode: "interval", interval_minutes: 1440, start_time: "21:00", top_n: 10 } },
  { title: t("Every few hours"), text: t("Every 3 hours from 9:00, quiet at night — short and fresh"),
    cfg: { name: t("Every 3 hours"), emoji: "⏱", schedule_mode: "interval", interval_minutes: 180, start_time: "09:00", quiet_enabled: true, quiet_from: "22:00", quiet_to: "08:00", detail: "brief", top_n: 6 } },
  { title: t("Morning briefing"), text: t("Weekdays at 8:30 — briefly, everything since last time"),
    cfg: { name: t("Morning briefing"), emoji: "☕", schedule_mode: "times", times: ["08:30"], days: [0, 1, 2, 3, 4], period_mode: "since_last", top_n: 7, detail: "brief" } },
  { title: t("Weekly review"), text: t("Every Sunday at 19:00 — the week in detail"),
    cfg: { name: t("Weekly review"), emoji: "🗞", schedule_mode: "interval", interval_minutes: 10080, start: `${nextWeekday(6)}T19:00`, top_n: 15, detail: "detailed" } },
  { title: t("Work chats"), text: t("Twice a day on weekdays — what was discussed, by chat, business tone"),
    cfg: { name: t("Work chats"), emoji: "💼", schedule_mode: "times", times: ["13:00", "18:30"], days: [0, 1, 2, 3, 4], period_mode: "since_last", grouping: "sources", tone: "business", top_n: 12 } },
  { title: t("Blank"), text: t("Default settings"), cfg: { name: t("New digest") } },
];

async function viewDigests(view) {
  const digests = await api("GET", "/digests");
  const tz = tzName();
  const tpls = TEMPLATES();
  view.innerHTML = `
    <h1>${esc(t("Digests"))}</h1>
    <p class="lead">${esc(t("Each digest has its own chats, schedule and style — for example, quick news every few hours and a calm weekly review of work chats."))}</p>
    <h2>${esc(t("New digest"))}</h2>
    <div class="templates">${tpls.map((x, i) => `<button class="tpl" data-tpl="${i}"><b>${esc(x.title)}</b><span>${esc(x.text)}</span></button>`).join("")}</div>
    ${digests.length ? `<h2>${esc(t("Your digests"))}</h2><div class="list">${digests.map((d) => `
      <div class="item"><div class="emoji">${esc(d.emoji || "📰")}</div>
        <div class="main"><a class="title" href="#/digest/${d.id}">${esc(d.name)}</a>
          <div class="sub">${esc(scheduleLabel(d))}, ${esc(t("{n} sources", { n: d.sources.length }))}, ${esc(d.enabled ? t("next {when}", { when: relDay(d.next_run, d.timezone || tz) }) : t("off"))}</div></div>
        <label class="switch" title="${esc(t("On"))}"><input type="checkbox" data-toggle="${d.id}" ${d.enabled ? "checked" : ""} aria-label="${esc(t("Enable {name}", { name: d.name }))}"><i></i></label>
        <a class="btn small" href="#/digest/${d.id}">${esc(t("Edit"))}</a>
      </div>`).join("")}</div>` : ""}`;
  $$("[data-tpl]", view).forEach((b) => b.onclick = () => busy(b, async () => {
    const d = await api("POST", "/digests", tpls[+b.dataset.tpl].cfg);
    location.hash = `#/digest/${d.id}`;
  }));
  $$("[data-toggle]", view).forEach((c) => c.onchange = async () => {
    try { await api("PUT", `/digests/${c.dataset.toggle}`, { enabled: c.checked }); toast(c.checked ? t("Enabled") : t("Disabled")); }
    catch (e) { toast(e.message, true); c.checked = !c.checked; }
  });
}

/* ================================================================ Editor */
async function viewEditor(view, id) {
  const [d, chats] = await Promise.all([api("GET", `/digests/${id}`), api("GET", "/chats")]);
  S.chats = chats;
  S.defaults = S.defaults || await api("GET", "/digest-defaults");
  const work = structuredClone(d);
  work.sources = Object.fromEntries(d.sources.map((s) => [s.peer_id, s.weight]));
  function payload() {
    const p = {};
    for (const k of Object.keys(S.defaults)) p[k] = work[k];
    p.sources = Object.entries(work.sources).map(([peer_id, weight]) => ({ peer_id: +peer_id, weight }));
    return p;
  }
  const snapshot = () => JSON.stringify(payload());
  const ed = { d: work, tab: "sources", filter: "all", q: "", orig: snapshot(), customInterval: false };
  ed.dirty = () => snapshot() !== ed.orig;
  editor = ed;
  const tz = () => work.timezone || tzName();
  const ready = S.state.telegram.state === "ready";

  view.innerHTML = `
    <div class="editor-head">
      <input class="emoji-in" id="eEmoji" value="${esc(work.emoji)}" maxlength="4" aria-label="${esc(t("Icon"))}">
      <input class="name" id="eName" value="${esc(work.name)}" aria-label="${esc(t("Name"))}" maxlength="80">
      <label class="row" style="gap:8px"><span class="switch"><input type="checkbox" id="eOn" ${work.enabled ? "checked" : ""}><i></i></span>${esc(t("On"))}</label>
    </div>
    <div class="editor">
      <section>
        <div class="tabs" role="tablist" id="tabs"></div>
        <div id="tab"></div>
        <div class="savebar">
          <button class="btn primary" id="save">${esc(t("Save"))}</button>
          <span class="hint" id="dirtyHint"></span>
          <span class="spacer"></span>
          <button class="btn ghost small" id="dup">${esc(t("Duplicate"))}</button>
          <button class="btn ghost small danger" id="del">${esc(t("Delete"))}</button>
        </div>
      </section>
      <aside class="preview">
        <div class="row" style="margin-bottom:10px">
          <button class="btn" id="prev" ${ready ? "" : "disabled"}>${esc(t("Build preview"))}</button>
          <button class="btn amber" id="sendNow" ${ready ? "" : "disabled"}>${esc(t("Send now"))}</button>
        </div>
        <div class="sheet placeholder" id="sheet">${esc(ready ? t("Click “Build preview” to see the digest with the current settings. Nothing is sent to Telegram.") : t("Preview works after you sign in to Telegram."))}</div>
        <div class="meta" id="pmeta"></div>
      </aside>
    </div>`;

  ed.markDirty = () => {
    const dirty = ed.dirty();
    $("#save").disabled = !dirty;
    $("#dirtyHint").textContent = dirty ? t("Unsaved changes") : t("All saved");
    renderTabs();
    $("#sendNow").textContent = work.deliver_to === "panel" ? t("Build now") : t("Send now");
    if (ed.tab === "schedule" && ed.schedUpdate) ed.schedUpdate();
  };
  $("#eName").oninput = (e) => { work.name = e.target.value; ed.markDirty(); };
  $("#eEmoji").oninput = (e) => { work.emoji = e.target.value; ed.markDirty(); };
  $("#eOn").onchange = (e) => { work.enabled = e.target.checked; ed.markDirty(); };

  const TABS = [["sources", t("Sources")], ["schedule", t("Schedule")], ["content", t("Content")],
    ["format", t("Message format")], ["delivery", t("Delivery")]];
  function renderTabs() {
    $("#tabs").innerHTML = TABS.map(([k, label]) => `<button role="tab" data-tab="${k}" aria-selected="${ed.tab === k}">${esc(label)}${k === "sources" ? `<span class="count">${Object.keys(work.sources).length}</span>` : ""}</button>`).join("");
    $$("#tabs button").forEach((b) => b.onclick = () => { ed.tab = b.dataset.tab; renderTabs(); ed.renderTab(); });
  }
  ed.renderTab = () => {
    ed.schedUpdate = null;
    const el = $("#tab");
    ({ sources: tabSources, schedule: tabSchedule, content: tabContent, format: tabFormat, delivery: tabDelivery })[ed.tab](el, ed, tz);
    bindFields(el, work, ed.markDirty);
  };
  renderTabs(); ed.renderTab(); ed.markDirty();

  async function save() {
    const saved = await api("PUT", `/digests/${work.id}`, payload());
    Object.assign(work, saved, { sources: Object.fromEntries(saved.sources.map((s) => [s.peer_id, s.weight])) });
    ed.orig = snapshot();
    ed.markDirty();
    return saved;
  }
  $("#save").onclick = (e) => busy(e.currentTarget, async () => { await save(); toast(t("Saved")); });
  $("#dup").onclick = (e) => busy(e.currentTarget, async () => {
    if (ed.dirty()) await save();
    const n = await api("POST", `/digests/${work.id}/duplicate`);
    location.hash = `#/digest/${n.id}`;
  });
  $("#del").onclick = (e) => {
    if (!confirm(t("Delete the digest “{name}”? Its history stays.", { name: work.name }))) return;
    busy(e.currentTarget, async () => { await api("DELETE", `/digests/${work.id}`); ed.orig = snapshot(); location.hash = "#/digests"; toast(t("Deleted")); });
  };
  const showResult = (r) => {
    const sheet = $("#sheet");
    sheet.classList.remove("placeholder");
    sheet.innerHTML = r.html; // built by the server from escaped text
    $$("a", sheet).forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
    const m = r.meta;
    $("#pmeta").innerHTML = esc(t("{n} messages from {s} sources, {period}.", { n: m.total, s: m.sources, period: m.period })) + " " +
      (r.used_llm ? esc(t("Summarised by AI.")) : r.llm_error ? `<span style="color:var(--rust)">${esc(t("AI did not answer: {e}", { e: r.llm_error }))}</span>` : esc(t("No AI — picked by popularity."))) +
      (r.filtered ? " " + esc(t("Topic filters left out {n} messages.", { n: r.filtered })) : "") + voiceNote(r.voice);
  };
  $("#prev").onclick = (e) => busy(e.currentTarget, async () => {
    if (ed.dirty()) await save();
    $("#sheet").classList.add("placeholder");
    $("#sheet").textContent = t("Collecting messages and writing the digest… With AI this can take up to a minute.");
    showResult(await api("POST", `/digests/${work.id}/preview`));
  });
  $("#sendNow").onclick = (e) => busy(e.currentTarget, async () => {
    if (ed.dirty()) await save();
    const r = await api("POST", `/digests/${work.id}/send`);
    showResult(r);
    if (r.delivered && r.channel === "panel") { toast(t("The digest is ready — it is in History")); showUnread((S.unread || 0) + 1); }
    else r.delivered ? toast(t("Sent")) : toast(t("Not sent: {e}", { e: r.error }), true);
  });
}

/* one line under the preview about voice messages */
function voiceNote(v) {
  if (!v || !(v.done || v.waiting || v.skipped_long || v.error)) return "";
  const parts = [];
  if (v.done) parts.push(t("{n} recordings turned into text.", { n: v.done }));
  if (v.skipped_long) parts.push(t("{n} long recordings skipped.", { n: v.skipped_long }));
  if (v.waiting && v.way === "none") parts.push(t("{n} recordings were not transcribed: no Telegram Premium and no speech service (Settings → Voice messages).", { n: v.waiting }));
  else if (v.waiting) parts.push(t("{n} recordings wait for the next digest.", { n: v.waiting }));
  const txt = esc(parts.join(" "));
  return " " + (v.error ? `<span style="color:var(--rust)">${txt} ${esc(t("Transcription error: {e}", { e: t(v.error, v.error_params) }))}</span>` : txt);
}

/* generic field binding: data-k="key" */
function bindFields(root, obj, onChange) {
  $$("[data-k]", root).forEach((el) => {
    const k = el.dataset.k;
    const ev = el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(ev, () => {
      if (el.type === "checkbox") obj[k] = el.checked;
      else if (el.type === "number" || el.type === "range") obj[k] = el.value === "" ? 0 : +el.value;
      else obj[k] = el.value;
      if (el.dataset.out) $(el.dataset.out).textContent = el.value;
      onChange();
    });
  });
  $$("[data-seg]", root).forEach((seg) => {
    const k = seg.dataset.seg;
    $$("button", seg).forEach((b) => {
      b.setAttribute("aria-pressed", String(String(obj[k]) === b.dataset.v));
      b.onclick = () => {
        obj[k] = isNaN(+b.dataset.v) || b.dataset.v === "" ? b.dataset.v : +b.dataset.v;
        $$("button", seg).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        onChange();
        if (seg.dataset.rerender) editor && editor.renderTab();
      };
    });
  });
}

const seg = (k, opts, rerender) => `<div class="seg" data-seg="${k}" ${rerender ? 'data-rerender="1"' : ""}>${opts.map(([v, l]) => `<button type="button" data-v="${v}">${esc(l)}</button>`).join("")}</div>`;
const check = (k, obj, title, sub = "") => `<label class="check"><input type="checkbox" data-k="${k}" ${obj[k] ? "checked" : ""}><span>${esc(title)}${sub ? `<small>${esc(sub)}</small>` : ""}</span></label>`;

function tagBox(id, list, placeholder) {
  return `<div class="tagbox" id="${id}">${list.map((x, i) => `<span class="chip">${esc(x)}<button type="button" data-rm="${i}" aria-label="${esc(t("Remove {x}", { x }))}">×</button></span>`).join("")}<input placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}"></div>`;
}
function bindTagBox(id, arr, onChange, rerender) {
  const box = $("#" + id);
  const input = $("input", box);
  const add = () => {
    const vals = input.value.split(",").map((s) => s.trim()).filter(Boolean);
    if (!vals.length) return;
    vals.forEach((v) => { if (!arr.includes(v)) arr.push(v); });
    input.value = "";
    onChange(); rerender(); $("#" + id + " input").focus();
  };
  input.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    if (e.key === "Backspace" && !input.value && arr.length) { arr.pop(); onChange(); rerender(); $("#" + id + " input").focus(); }
  };
  input.onblur = add;
  $$("[data-rm]", box).forEach((b) => b.onclick = () => { arr.splice(+b.dataset.rm, 1); onChange(); rerender(); });
}

/* ---------- per-chat options: topic filter and voice transcription */
const aiOn = () => (S.state.settings.llm.provider || "none") !== "none";
const topicLabel = (id) => { const x = (S.state.topics || []).find((c) => c.id === id); return x ? t(x.label) : id; };

/* the "Filters" button: looks like a dropdown and tells what is set; opens the chat settings */
function filterPick(c) {
  const f = c.filter || {};
  const names = (f.topics || []).map(topicLabel);
  let label = t("No filter");
  if (f.mode && names.length) {
    const list = names.slice(0, 2).join(", ") + (names.length > 2 ? ` +${names.length - 2}` : "");
    label = f.mode === "only" ? t("Only: {list}", { list }) : t("Without: {list}", { list });
  }
  const full = f.mode && names.length ? names.join(", ") : "";
  return `<button type="button" class="pick${f.mode && names.length ? " on" : ""}" data-opt="${c.peer_id}" aria-haspopup="dialog"
    title="${esc(t("Topics and voice messages") + (full ? ": " + full : ""))}"><span class="pick-t">${esc(label)}</span>${c.voice ? `<span class="pick-v" title="${esc(t("Voice messages and video notes are transcribed"))}">🎤</span>` : ""}</button>`;
}

/* what transcription will do right now, in plain words */
function speechNote() {
  const sp = S.state.speech || {};
  if (sp.way === "telegram") return { cls: "ok", text: t("Your account has Telegram Premium, so Telegram itself turns voice messages and video notes into text. It is free and unlimited, and the recording does not go to anyone else.") };
  if (sp.way === "service") return { cls: "ok", text: sp.premium
    ? t("Recordings are sent to the speech service from Settings, even though you have Premium — you chose this there.")
    : t("Without Telegram Premium, recordings are sent to the speech service from Settings. It is paid per minute of audio, usually cents per day.") };
  const mode = S.state.settings.speech?.mode;
  if (mode === "off") return { cls: "bad", text: t("Transcription is turned off in Settings → Voice messages. Until you turn it on, recordings are skipped.") };
  return { cls: "bad", text: t("Your account has no Telegram Premium and no speech service is set up. Without Premium Telegram gives only a couple of free transcriptions a week, so recordings will be skipped. Add a speech service in Settings → Voice messages, or get Premium.") };
}

function chatOptionsDialog(chat, onSaved) {
  const work = { mode: chat.filter?.mode || "", topics: [...(chat.filter?.topics || [])], voice: !!chat.voice };
  if (!work.mode) work.mode = "";
  let dlg = $("#chatDlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "chatDlg"; dlg.className = "modal wide"; document.body.append(dlg); }
  const catalog = S.state.topics || [];
  const ids = new Set(catalog.map((c) => c.id));
  const render = () => {
    const own = work.topics.filter((x) => !ids.has(x));
    const ai = aiOn();
    const sn = speechNote();
    dlg.innerHTML = `<h2>${esc(chat.title)}</h2>
      <p class="hint" style="margin-top:-6px">${esc(t("These settings belong to the chat and apply in every digest that uses it."))}</p>

      <h3>${esc(t("Topics"))}</h3>
      <div class="seg" id="fmode">${[["", t("No filter")], ["only", t("Only these topics")], ["except", t("Everything except")]].map(([v, l]) => `<button type="button" data-v="${v}" aria-pressed="${work.mode === v}">${esc(l)}</button>`).join("")}</div>
      <div ${work.mode ? "" : "hidden"}>
        <p class="hint">${esc(work.mode === "only" ? t("Only messages about the chosen topics get into digests.") : t("Messages about the chosen topics are left out; everything else stays."))}</p>
        <div class="pills topics" id="tcat">${catalog.map((c) => `<button type="button" class="pill" data-t="${esc(c.id)}" aria-pressed="${work.topics.includes(c.id)}">${esc(t(c.label))}</button>`).join("")}</div>
        <label class="f" style="margin-top:12px"><span>${esc(t("Your own topics"))}</span>${tagBox("townBox", own, t("e.g. Tesla, electric cars — Enter to add"))}
          <span class="hint">${esc(ai ? t("Describe a topic in a few words; the AI understands it by meaning.") : t("Without AI each topic is a list of words to look for, separated by commas. Word beginnings work: “electr” finds “electric” and “electricity”."))}</span></label>
        <div class="callout ${ai ? "ok" : ""}" style="margin:14px 0 0">${ai
          ? `<b>${esc(t("Filtering by meaning (AI is connected)"))}</b><p>${esc(t("The AI reads each message and decides whether it is about the topic, even if the topic is never named: a post about winter tyres counts as “Cars”, a joke that mentions a car does not. Each message is checked once and the answer is remembered, so this costs little."))}</p>`
          : `<b>${esc(t("Filtering by words (no AI)"))}</b><p>${esc(t("Without AI Sift only looks for words: “Cars” finds messages with car, sedan, Toyota and similar words in several languages. It cannot judge the meaning: a post that never names the topic is missed, and a passing mention counts as a match. Connect AI in Settings to filter by meaning."))}</p>`}</div>
      </div>

      <h3 style="margin-top:22px">${esc(t("Voice messages and video notes"))}</h3>
      <label class="check"><input type="checkbox" id="cvoice" ${work.voice ? "checked" : ""}><span>${esc(t("Turn them into text for digests"))}<small>${esc(chat.voices ? t("{n} recordings collected in this chat", { n: chat.voices }) : t("No recordings collected in this chat yet"))}</small></span></label>
      <div class="callout ${sn.cls}" style="margin:10px 0 0" ${work.voice ? "" : "hidden"}><p style="margin:0">${esc(sn.text)}</p></div>
      <p class="hint">${esc(t("Turn this on only where recordings matter, such as a work group: each one is transcribed once, the most popular first. Long recordings and the limit per digest are set in Settings."))}</p>

      <div class="row" style="margin-top:18px"><button class="btn primary" id="coSave">${esc(t("Save"))}</button><button class="btn ghost" id="coCancel">${esc(t("Cancel"))}</button>
        <span class="spacer"></span><a class="hint" href="#/settings" id="coSet">${esc(t("Settings"))}</a></div>`;
    $$("#fmode button", dlg).forEach((b) => b.onclick = () => { work.mode = b.dataset.v; render(); });
    $$("#tcat [data-t]", dlg).forEach((b) => b.onclick = () => {
      const id = b.dataset.t;
      work.topics = work.topics.includes(id) ? work.topics.filter((x) => x !== id) : [...work.topics, id];
      b.setAttribute("aria-pressed", work.topics.includes(id));
    });
    if (work.mode) bindTagBox("townBox", own, () => { work.topics = [...work.topics.filter((x) => ids.has(x)), ...own]; }, render);
    $("#cvoice", dlg).onchange = (e) => { work.voice = e.target.checked; render(); };
    $("#coCancel", dlg).onclick = () => dlg.close();
    $("#coSet", dlg).onclick = () => dlg.close();
    $("#coSave", dlg).onclick = (e) => busy(e.currentTarget, async () => {
      if (work.mode && !work.topics.length) throw new Error(t("Choose at least one topic or turn the filter off"));
      const r = await api("PUT", `/chats/${chat.peer_id}/options`, { filter: { mode: work.mode, topics: work.topics }, voice: work.voice });
      chat.filter = r.filter; chat.voice = r.voice;
      dlg.close(); toast(t("Saved")); onSaved && onSaved();
    });
  };
  render();
  dlg.showModal();
}

/* ---------- tab: Sources */
function tabSources(el, ed) {
  const w = ed.d;
  const ready = S.state.telegram.state === "ready";
  if (!S.chats.length) {
    el.innerHTML = ready
      ? `<div class="empty">${esc(t("The chat list is not loaded yet."))}<br><br><button class="btn primary" id="refreshChats">${esc(t("Load my channels and groups"))}</button></div>`
      : needTelegram();
    const b = $("#refreshChats", el);
    if (b) b.onclick = () => busy(b, async () => { S.chats = await api("POST", "/chats/refresh"); ed.renderTab(); });
    return;
  }
  const q = ed.q.toLowerCase();
  const list = S.chats.filter((c) =>
    (ed.filter === "all" || (ed.filter === "on" ? c.peer_id in w.sources : c.kind === ed.filter)) &&
    (!q || (c.title || "").toLowerCase().includes(q) || (c.username || "").toLowerCase().includes(q)));
  el.innerHTML = `
    <p class="hint" style="margin-top:0">${esc(t("Tick where to collect messages from. Priority decides how easily a message gets in: “Top” almost always, “Low” only when very popular."))}</p>
    <div class="row" style="margin-bottom:10px">
      <input type="search" id="q" placeholder="${esc(t("Search by name"))}" value="${esc(ed.q)}" style="max-width:260px" aria-label="${esc(t("Search chats"))}">
      <div class="seg" id="flt">${[["all", t("All")], ["channel", t("Channels")], ["group", t("Groups")], ["on", t("Selected")]].map(([v, l]) => `<button type="button" data-v="${v}" aria-pressed="${ed.filter === v}">${esc(l)}</button>`).join("")}</div>
      <span class="spacer"></span>
      <button class="btn small" id="refresh" ${ready ? "" : "disabled"} title="${esc(t("If you joined new chats"))}">${esc(t("Refresh list"))}</button>
    </div>
    <div class="row" style="margin-bottom:8px">
      <span class="hint">${esc(t("Showing {a} of {b}, selected {c}", { a: list.length, b: S.chats.length, c: Object.keys(w.sources).length }))}</span><span class="spacer"></span>
      <button class="btn ghost small" id="selAll">${esc(t("Select shown"))}</button>
      <button class="btn ghost small" id="selNone">${esc(t("Unselect shown"))}</button>
    </div>
    <div class="chatlist">${list.length ? list.map((c) => {
      const on = c.peer_id in w.sources;
      const cid = "c" + String(c.peer_id).replace("-", "m");
      const meta = [c.kind === "channel" ? t("channel") : t("group"), c.username ? "@" + c.username : t("private"),
        c.members ? t("{n} members", { n: c.members.toLocaleString(loc().code) }) : ""].filter(Boolean).join(", ");
      return `<div class="chat${on ? " on" : ""}">
        <input type="checkbox" id="${cid}" data-peer="${c.peer_id}" ${on ? "checked" : ""}>
        <label class="t" for="${cid}">${esc(c.title)}<br><span class="k">${esc(meta)}</span></label>
        <span class="chatopts">${filterPick(c)}
        ${on ? `<select data-w="${c.peer_id}" aria-label="${esc(t("Priority"))}">${WEIGHTS().map(([v, l]) => `<option value="${v}" ${+w.sources[c.peer_id] === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>` : ""}</span>
      </div>`;
    }).join("") : `<div class="empty">${esc(t("Nothing found."))}</div>`}</div>`;

  const qi = $("#q", el);
  qi.oninput = () => { ed.q = qi.value; const pos = qi.selectionStart; ed.renderTab(); const n = $("#q"); n.focus(); n.setSelectionRange(pos, pos); };
  $$("#flt button", el).forEach((b) => b.onclick = () => { ed.filter = b.dataset.v; ed.renderTab(); });
  $$("[data-peer]", el).forEach((c) => c.onchange = () => {
    if (c.checked) w.sources[c.dataset.peer] = 1; else delete w.sources[c.dataset.peer];
    ed.markDirty(); ed.renderTab();
  });
  $$("[data-w]", el).forEach((s) => { s.onchange = () => { w.sources[s.dataset.w] = +s.value; ed.markDirty(); }; });
  $$("[data-opt]", el).forEach((b) => b.onclick = () => chatOptionsDialog(S.chats.find((c) => String(c.peer_id) === b.dataset.opt), () => ed.renderTab()));
  $("#selAll", el).onclick = () => { list.forEach((c) => { if (!(c.peer_id in w.sources)) w.sources[c.peer_id] = 1; }); ed.markDirty(); ed.renderTab(); };
  $("#selNone", el).onclick = () => { list.forEach((c) => delete w.sources[c.peer_id]); ed.markDirty(); ed.renderTab(); };
  $("#refresh", el).onclick = (e) => busy(e.currentTarget, async () => { S.chats = await api("POST", "/chats/refresh"); ed.renderTab(); toast(t("Chat list updated")); });
}

/* ---------- tab: Schedule */
const SCHED_KEYS = ["schedule_mode", "interval_minutes", "start", "quiet_enabled", "quiet_from", "quiet_to", "times", "days", "timezone"];

function tabSchedule(el, ed, tz) {
  const w = ed.d;
  const interval = w.schedule_mode !== "times";
  const isPreset = INTERVAL_PRESETS.includes(w.interval_minutes) && !ed.customInterval;
  const sub = splitInterval(w.interval_minutes);
  const names = dayNames();
  const daysHtml = `<div class="days">${names.map((n, i) => `<button type="button" data-day="${i}" class="${i > 4 ? "we" : ""}" aria-pressed="${w.days.includes(i)}">${esc(n)}</button>`).join("")}</div>
    <div class="row" style="margin-top:8px">
      <button class="btn ghost small" data-days="0,1,2,3,4,5,6">${esc(t("Every day"))}</button>
      <button class="btn ghost small" data-days="0,1,2,3,4">${esc(t("Weekdays"))}</button>
      <button class="btn ghost small" data-days="5,6">${esc(t("Weekends"))}</button></div>`;

  const intervalHtml = `
    <div class="block"><h3>${esc(t("How often"))}</h3>
      <div class="pills" id="presets">${INTERVAL_PRESETS.map((m) => `<button type="button" class="pill" data-iv="${m}" aria-pressed="${isPreset && w.interval_minutes === m}">${esc(amount(m))}</button>`).join("")}
        <button type="button" class="pill" id="customBtn" aria-pressed="${!isPreset}">${esc(t("Custom…"))}</button></div>
      <div class="row" style="margin-top:10px" ${isPreset ? "hidden" : ""} id="customRow">
        <span>${esc(t("Every"))}</span>
        <input type="number" id="ciN" min="1" max="999" value="${sub.n}" style="width:90px" aria-label="${esc(t("Number"))}">
        <select id="ciU" style="width:auto" aria-label="${esc(t("Unit"))}">${["min", "hour", "day", "week"].map((u) => `<option value="${u}" ${u === sub.unit ? "selected" : ""}>${esc(loc().unitName(u))}</option>`).join("")}</select>
        <span class="hint">${esc(t("from 30 minutes to 8 weeks"))}</span>
      </div></div>
    <div class="block grid2">
      <label class="f"><span>${esc(t("First digest"))}</span>
        <input type="datetime-local" data-k="start" value="${esc(w.start)}">
        <span class="hint">${esc(t("The next ones follow at the same step after it. Change the time here to move all deliveries."))}</span></label>
    </div>
    ${w.interval_minutes < 1440 ? `
    <div class="block"><h3>${esc(t("Only on these days"))}</h3>${daysHtml}</div>
    <div class="block">
      ${check("quiet_enabled", w, t("Quiet hours"), t("Don't send at night — deliveries resume after the quiet hours"))}
      <div class="row" style="margin-left:26px" ${w.quiet_enabled ? "" : "hidden"} id="quietRow">
        ${esc(t("from"))} <input type="time" data-k="quiet_from" value="${esc(w.quiet_from)}" style="width:auto">
        ${esc(t("to"))} <input type="time" data-k="quiet_to" value="${esc(w.quiet_to)}" style="width:auto"></div>
    </div>` : ""}
    <p class="hint block">${esc(t("Each digest contains everything that arrived since the previous one — nothing is lost or repeated."))}</p>`;

  const presets = [[6, amount(360)], [12, amount(720)], [24, amount(1440)], [72, amount(4320)], [168, amount(10080)]];
  const timesHtml = `
    <div class="block"><h3>${esc(t("Delivery times"))}</h3>
      <div class="chips">${w.times.map((x, i) => `<span class="chip">${x}<button type="button" data-rmt="${i}" aria-label="${esc(t("Remove {x}", { x }))}">×</button></span>`).join("")}
        <input type="time" id="newTime" style="width:auto" aria-label="${esc(t("New time"))}"><button class="btn small" id="addTime">${esc(t("Add time"))}</button></div></div>
    <div class="block"><h3>${esc(t("Days"))}</h3>${daysHtml}</div>
    <div class="block"><h3>${esc(t("What period to include"))}</h3>
      ${seg("period_mode", [["since_last", t("Since the previous digest")], ["window", t("A fixed period")]], true)}
      ${w.period_mode === "window" ? `<div class="row" style="margin-top:10px">
        ${presets.map(([h, l]) => `<button type="button" class="btn small${w.period_hours === h ? " primary" : ""}" data-ph="${h}">${esc(l)}</button>`).join("")}
        <label class="row" style="gap:6px">${esc(t("or"))} <input type="number" min="1" max="1488" data-k="period_hours" value="${w.period_hours}" style="width:90px"> ${esc(t("h"))}</label></div>`
        : `<p class="hint">${esc(t("Everything that arrived after the previous digest. The very first one covers the last 24 hours."))}</p>`}
    </div>`;

  el.innerHTML = `
    ${seg("schedule_mode", [["interval", t("Every…")], ["times", t("At exact times")]], true)}
    <div class="sched-summary" id="ssum"></div>
    <div class="upcoming" id="upc"></div>
    <div id="strip"></div>
    ${interval ? intervalHtml : timesHtml}
    <div class="grid2 block">
      <label class="f"><span>${esc(t("Time zone of this digest"))}</span>
        <input type="text" data-k="timezone" list="tzlist" value="${esc(w.timezone)}" placeholder="${esc(t("as in settings: {tz}", { tz: tzName() }))}">
        <datalist id="tzlist">${zoneOptions()}</datalist></label>
      <div style="padding-top:22px">${check("skip_if_empty", w, t("Don't send an empty digest"), t("When nothing worth reading arrived"))}</div>
    </div>
    <h3 class="block">${esc(t("Extra dates"))}</h3>
    <p class="hint" style="margin-top:0">${esc(t("A one-off digest on a specific day and time, besides the schedule — before a meeting or after a holiday."))}</p>
    <div id="dates" class="chips" style="margin-bottom:10px"></div>
    <div class="row"><input type="datetime-local" id="newDate" style="width:auto" aria-label="${esc(t("Date and time"))}"><button class="btn small" id="addDate">${esc(t("Schedule"))}</button></div>`;

  const rr = () => { ed.markDirty(); ed.renderTab(); };
  // interval presets & custom
  $$("[data-iv]", el).forEach((b) => b.onclick = () => { ed.customInterval = false; w.interval_minutes = +b.dataset.iv; rr(); });
  const cb = $("#customBtn", el);
  if (cb) cb.onclick = () => { ed.customInterval = true; rr(); };
  const applyCustom = () => {
    const n = Math.max(1, +$("#ciN", el).value || 1);
    w.interval_minutes = Math.min(80640, Math.max(30, n * UNIT_MIN[$("#ciU", el).value]));
    ed.markDirty();
  };
  if ($("#ciN", el)) { $("#ciN", el).oninput = applyCustom; $("#ciU", el).onchange = () => { applyCustom(); ed.renderTab(); }; }
  const qe = $("[data-k=quiet_enabled]", el);
  if (qe) qe.addEventListener("change", () => { $("#quietRow", el).hidden = !qe.checked; });
  // exact times
  $$("[data-rmt]", el).forEach((b) => b.onclick = () => { w.times.splice(+b.dataset.rmt, 1); rr(); });
  const at = $("#addTime", el);
  if (at) at.onclick = () => {
    const v = $("#newTime", el).value;
    if (!v) return toast(t("Pick a time"), true);
    if (!w.times.includes(v)) w.times = [...w.times, v].sort();
    rr();
  };
  $$("[data-day]", el).forEach((b) => b.onclick = () => {
    const i = +b.dataset.day;
    w.days = w.days.includes(i) ? w.days.filter((x) => x !== i) : [...w.days, i].sort();
    rr();
  });
  $$("[data-days]", el).forEach((b) => b.onclick = () => { w.days = b.dataset.days.split(",").map(Number); rr(); });
  $$("[data-ph]", el).forEach((b) => b.onclick = () => { w.period_hours = +b.dataset.ph; rr(); });

  // live summary + upcoming deliveries from the server (same logic as the scheduler)
  const refresh = debounce(async () => {
    const body = Object.fromEntries(SCHED_KEYS.map((k) => [k, w[k]]));
    try {
      const r = await api("POST", "/schedule/preview", body);
      const zone = tz();
      if (!$("#upc")) return;
      $("#upc").innerHTML = r.upcoming.length
        ? `<span style="background:none;padding-left:0;color:var(--muted)">${esc(t("Next:"))}</span>` + r.upcoming.map((x) => `<span>${esc(relDay(x, zone))}</span>`).join("")
        : `<span>${esc(t("No deliveries planned — check the days and times"))}</span>`;
      $("#strip").innerHTML = dayStrip(r.today.map((time) => ({ time })), zone);
    } catch (e) { if ($("#upc")) $("#upc").innerHTML = `<span>${esc(e.message)}</span>`; }
  }, 250);
  ed.schedUpdate = () => {
    const s = $("#ssum");
    if (s) s.textContent = scheduleLabel(w) + (w.schedule_mode === "times" ? "" : "");
    refresh();
  };
  ed.schedUpdate();

  const renderDates = async () => {
    const list = await api("GET", `/digests/${w.id}/dates`);
    const box = $("#dates", el);
    if (!box) return;
    box.innerHTML = list.length ? list.map((o) => `<span class="chip">${esc(fmtTs(o.at_ts, tz()))}<button type="button" data-rmd="${o.id}" aria-label="${esc(t("Cancel"))}">×</button></span>`).join("") : `<span class="hint">${esc(t("None yet."))}</span>`;
    $$("[data-rmd]", box).forEach((b) => b.onclick = async () => { await api("DELETE", `/dates/${b.dataset.rmd}`); renderDates(); });
  };
  renderDates();
  $("#addDate", el).onclick = (e) => busy(e.currentTarget, async () => {
    const v = $("#newDate", el).value;
    if (!v) throw new Error(t("Pick a date and time"));
    await api("POST", `/digests/${w.id}/dates`, { at: v });
    $("#newDate", el).value = "";
    renderDates(); toast(t("Scheduled"));
  });
}

/* ---------- tab: Content */
function tabContent(el, ed) {
  const w = ed.d;
  const llmOn = S.state.settings.llm.provider !== "none";
  const known = ["", ...AI_LANGS];
  const custom = !known.includes(w.language);
  el.innerHTML = `
    ${llmOn ? "" : `<div class="callout"><b>${esc(t("AI is not connected"))}</b><p>${esc(t("Without it the digest is simply the most popular messages as they are. Summaries, merging duplicates, topics, tone and language need an AI."))}</p><a class="btn small" href="#/settings">${esc(t("Connect"))}</a></div>`}
    <div class="counts">
      <label class="f"><span>${esc(t("Messages in the digest"))}</span>
        <input type="number" min="1" max="800" id="totalN" value="${Math.max(w.total_n || 0, w.top_n)}"></label>
      <label class="f"><span>${esc(t("Of them with a summary"))}: <output id="topOut">${w.top_n}</output></span>
        <input type="range" min="1" max="100" id="topN" value="${w.top_n}"></label>
    </div>
    <p class="hint" id="countHint"></p>
    <h3>${esc(t("Detail"))}</h3>
    ${seg("detail", [["brief", t("Brief")], ["normal", t("Normal")], ["detailed", t("Detailed")]])}
    <p class="hint">${esc(t("Brief — one sentence per item. Detailed — 3–4 sentences with context."))}</p>
    <h3 class="block">${esc(t("Grouping"))}</h3>
    ${seg("grouping", [["topics", t("By topic")], ["sources", t("By chat")], ["flat", t("Single list")]])}
    <h3 class="block">${esc(t("Tone"))}</h3>
    ${seg("tone", [["neutral", t("Neutral")], ["friendly", t("Friendly")], ["business", t("Business")]])}
    <div class="grid2 block">
      <label class="f"><span>${esc(t("Digest language"))}</span>
        <select id="langSel2">${known.map((l) => `<option value="${esc(l)}" ${l === w.language ? "selected" : ""}>${esc(l || t("Same as the interface"))}</option>`).join("")}<option value="__other" ${custom ? "selected" : ""}>${esc(t("Other…"))}</option></select>
        <input type="text" id="langOther" value="${custom ? esc(w.language) : ""}" placeholder="${esc(t("e.g. Nederlands"))}" style="margin-top:6px" ${custom ? "" : "hidden"}>
        <span class="hint">${esc(t("Translates even if the chats are in other languages."))}</span></label>
      <div style="padding-top:22px">${check("overview", w, t("“Main point” intro"), t("1–2 sentences at the top"))}</div>
    </div>
    <h3>${esc(t("What matters more"))}</h3>
    <label class="f"><span>${esc(t("Keywords and topics"))}</span>${tagBox("kw", w.keywords, t("e.g. jobs, release, deadline — Enter"))}
      <span class="hint">${esc(t("Messages with these words rank higher."))}</span></label>
    <label class="f"><span>${esc(t("Exclude"))}</span>${tagBox("bl", w.blacklist, t("Messages with these words are dropped — Enter"))}</label>
    <div class="grid2">
      <div>${check("skip_ads", w, t("Drop ads and giveaways"), t("By markers like #ad, promo code, giveaway"))}
        ${check("include_groups", w, t("Include groups and chats"), t("Off — channels only"))}</div>
      <label class="f"><span>${esc(t("Minimum message length"))}</span><input type="number" min="0" max="1000" data-k="min_length" value="${w.min_length}">
        <span class="hint">${esc(t("Shorter ones count as noise (“ok”, “+”)."))}</span></label>
    </div>
    <label class="f"><span>${esc(t("Your wishes for the AI"))}</span>
      <textarea data-k="custom_prompt" placeholder="${esc(t("For example: “List prices and dates separately. Always include AI news. Plain words, no jargon.”"))}">${esc(w.custom_prompt)}</textarea></label>`;
  const ls = $("#langSel2", el), lo = $("#langOther", el);
  ls.onchange = () => {
    if (ls.value === "__other") { lo.hidden = false; lo.focus(); w.language = lo.value; }
    else { lo.hidden = true; w.language = ls.value; }
    ed.markDirty();
  };
  lo.oninput = () => { w.language = lo.value; ed.markDirty(); };
  const totalIn = $("#totalN", el), topIn = $("#topN", el);
  const countHint = () => {
    const total = Math.max(w.total_n || 0, w.top_n), rest = total - w.top_n;
    $("#countHint", el).textContent = rest > 0
      ? t("{top} with a summary, then {rest} more one line each: the first sentence and a link. In the panel those lines are grey.", { top: w.top_n, rest })
      : t("All {top} come with a summary. Make the first number bigger to get more messages as single lines after them.", { top: w.top_n });
  };
  totalIn.oninput = () => {
    const v = Math.max(1, Math.min(800, +totalIn.value || 1));
    w.total_n = v;
    if (w.top_n > v) { w.top_n = v; topIn.value = v; $("#topOut", el).textContent = v; }
    countHint(); ed.markDirty();
  };
  topIn.oninput = () => {
    w.top_n = +topIn.value; $("#topOut", el).textContent = w.top_n;
    if (w.top_n > (+totalIn.value || 0)) { totalIn.value = w.top_n; w.total_n = w.top_n; }
    countHint(); ed.markDirty();
  };
  countHint();
  bindTagBox("kw", w.keywords, ed.markDirty, ed.renderTab);
  bindTagBox("bl", w.blacklist, ed.markDirty, ed.renderTab);
}

/* ---------- tab: Message format */
function tabFormat(el, ed) {
  const w = ed.d;
  el.innerHTML = `
    <p class="hint" style="margin-top:0">${esc(t("How the digest looks in Telegram. Build a preview on the right to compare."))}</p>
    ${check("show_header", w, t("Header with name and date"), t("First line: icon, name, time and number of messages"))}
    ${check("show_emoji", w, t("Emoji markers"), t("🔹 for topics, ⚡ for the intro, • for items"))}
    ${check("show_links", w, t("Links to the original messages"), t("The chat name in brackets becomes a link"))}
    ${check("show_stats", w, t("Show views"), t("👁 12.4K next to the link"))}
    <label class="f narrow block"><span>${esc(t("Signature at the end"))}</span>
      <input type="text" data-k="footer" value="${esc(w.footer)}" maxlength="200" placeholder="${esc(t("e.g. Have a nice evening!"))}"></label>`;
}

/* ---------- tab: Delivery */
function tabDelivery(el, ed) {
  const w = ed.d;
  const isMe = !w.destination || w.destination === "me";
  const where = w.deliver_to || "telegram";
  const opt = (v, title, sub) => `<button type="button" class="where-opt" data-w="${v}" aria-pressed="${where === v}"><b>${esc(title)}</b><span>${esc(sub)}</span></button>`;
  el.innerHTML = `
    <h3 style="margin-top:0">${esc(t("Where the digest appears"))}</h3>
    <div class="where">
      ${opt("telegram", t("In Telegram"), t("A message in Saved Messages or another chat"))}
      ${opt("panel", t("Only in Sift"), t("Read it here in History — Telegram stays clean"))}
      ${opt("both", t("Both"), t("A message in Telegram and a copy here"))}
    </div>
    ${where === "panel" ? `<p class="hint">${esc(t("New digests appear in History with a number next to it. Sift must be running at the scheduled time, as usual. Telegram is still used to read your channels."))}</p>` : `
    <h3 class="block">${esc(t("Where to send"))}</h3>
    <div class="seg" id="dst"><button type="button" data-v="me" aria-pressed="${isMe}">${esc(t("Saved Messages"))}</button><button type="button" data-v="other" aria-pressed="${!isMe}">${esc(t("Another chat"))}</button></div>
    <div ${isMe ? "hidden" : ""} style="margin-top:14px" class="narrow">
      <label class="f"><span>${esc(t("User, channel or group"))}</span>
        <div class="row" style="flex-wrap:nowrap"><input type="text" id="dstIn" value="${isMe ? "" : esc(w.destination)}" placeholder="${esc(t("@username or t.me/channel"))}">
        <button class="btn" id="dstCheck" type="button">${esc(t("Check"))}</button></div>
        <span class="hint">${esc(t("If the program runs on a separate number, enter your main account's @username here. For a channel, the account must be its admin."))}</span></label>
    </div>
    <h3 class="block">${esc(t("Notification"))}</h3>
    ${check("silent", w, t("Silent"), t("Arrives without sound"))}
    ${check("pin", w, t("Pin the digest"), t("Handy when digests go to a separate channel"))}`}`;
  $$("[data-w]", el).forEach((b) => b.onclick = () => { w.deliver_to = b.dataset.w; ed.markDirty(); ed.renderTab(); });
  $$("#dst button", el).forEach((b) => b.onclick = () => {
    w.destination = b.dataset.v === "me" ? "me" : ($("#dstIn", el).value.trim() || "");
    ed.markDirty(); ed.renderTab();
    if (b.dataset.v === "other") $("#dstIn").focus();
  });
  const inp = $("#dstIn", el);
  if (!inp) return;
  inp.oninput = () => { w.destination = inp.value.trim(); ed.markDirty(); };
  $("#dstCheck", el).onclick = (e) => busy(e.currentTarget, async () => {
    const r = await api("POST", "/telegram/check", { destination: inp.value.trim() });
    toast(t("Found: {name}", { name: r.name }));
  });
}

/* ================================================================ Chats */
async function viewChats(view) {
  const [chats, digests] = await Promise.all([api("GET", "/chats"), api("GET", "/digests")]);
  const names = Object.fromEntries(digests.map((d) => [d.id, d.name]));
  const ready = S.state.telegram.state === "ready";
  view.innerHTML = `
    <div class="row"><h1>${esc(t("Chats"))}</h1><span class="spacer"></span>
      <button class="btn" id="refresh" ${ready ? "" : "disabled"}>${esc(t("Refresh from Telegram"))}</button></div>
    <p class="lead">${esc(t("All channels and groups of your account. Messages are collected only from those selected in at least one digest."))}</p>
    ${needTelegram()}
    <input type="search" id="q" placeholder="${esc(t("Search"))}" style="max-width:300px;margin-bottom:12px" aria-label="${esc(t("Search"))}">
    ${chats.length ? `<table class="t"><thead><tr><th>${esc(t("Name"))}</th><th>${esc(t("Type"))}</th><th class="num">${esc(t("Members"))}</th><th class="num">${esc(t("Collected"))}</th><th>${esc(t("Latest"))}</th><th>${esc(t("In digests"))}</th><th>${esc(t("Filters"))}</th></tr></thead>
    <tbody>${chats.map((c) => `<tr data-name="${esc((c.title + " " + (c.username || "")).toLowerCase())}">
      <td>${esc(c.title)}${c.username ? `<br><span class="hint">@${esc(c.username)}</span>` : ""}</td>
      <td>${esc(c.kind === "channel" ? t("Channel") : t("Group"))}</td>
      <td class="num">${c.members ? c.members.toLocaleString(loc().code) : "—"}</td>
      <td class="num">${c.stored || "—"}</td>
      <td>${c.last_ts ? esc(fmtTs(c.last_ts)) : "—"}</td>
      <td>${c.digests.length ? c.digests.map((id) => `<a class="badge amber" href="#/digest/${id}">${esc(names[id] || id)}</a>`).join(" ") : `<span class="hint">${esc(t("not selected"))}</span>`}</td>
      <td>${filterPick(c)}</td></tr>`).join("")}</tbody></table>`
    : `<div class="list"><div class="empty">${esc(ready ? t("Click “Refresh from Telegram” to load the list.") : t("Sign in to Telegram first."))}</div></div>`}
    <p class="hint" style="margin-top:12px">${esc(t("The Filters column opens the chat's settings: which topics to keep or leave out, and whether to turn voice messages and video notes into text."))}</p>`;
  $("#q").oninput = (e) => { const q = e.target.value.toLowerCase(); $$("tbody tr", view).forEach((tr) => tr.hidden = !tr.dataset.name.includes(q)); };
  $$("[data-opt]", view).forEach((b) => b.onclick = () => chatOptionsDialog(chats.find((c) => String(c.peer_id) === b.dataset.opt), () => route(true)));
  $("#refresh").onclick = (e) => busy(e.currentTarget, async () => { await api("POST", "/chats/refresh"); route(true); toast(t("Chat list updated")); });
}

/* ================================================================ History */
function histRow(h) {
  const trig = { schedule: t("on schedule"), manual: t("manually"), command: t("by command"), date: t("on a date"), preview: t("preview") }[h.trigger] || h.trigger;
  const inPanel = h.channel === "panel";
  const badge = !h.delivered ? `<span class="badge bad" title="${esc(h.error || "")}">${esc(t("not delivered"))}</span>`
    : inPanel ? `<span class="badge">${esc(t("in Sift"))}</span>`
    : h.channel === "both" ? `<span class="badge ok">${esc(t("in Sift and Telegram"))}</span>`
    : `<span class="badge ok">${esc(t("delivered"))}</span>`;
  return `<details class="hist${h.read === 0 ? " unread" : ""}" data-id="${h.id}"><summary>
      <span class="main" style="flex:1">${h.read === 0 ? `<span class="dot" title="${esc(t("new"))}"></span>` : ""}<b>${esc(h.name)}</b><span class="hint"> — ${esc(fmtTs(h.ts))}, ${esc(trig)}, ${esc(t("{n} messages", { n: h.messages }))}</span></span>
      ${badge}
    </summary><div class="body">${h.html}${h.error ? `\n\n<span class="hint">${esc(h.error)}</span>` : ""}</div></details>`;
}

/* Opening an unread digest marks it read; links inside open in a new tab. */
function wireHist(root) {
  $$(".hist .body a", root).forEach((a) => { a.target = "_blank"; a.rel = "noopener noreferrer"; });
  $$(".hist.unread", root).forEach((el) => el.addEventListener("toggle", async () => {
    if (!el.open || !el.classList.contains("unread")) return;
    el.classList.remove("unread"); $(".dot", el)?.remove();
    try { showUnread((await api("POST", `/history/${el.dataset.id}/read`)).unread); } catch { /* ignore */ }
  }));
}

async function viewHistory(view, _, filter = "") {
  const [items, digests] = await Promise.all([api("GET", `/history?limit=100${filter ? "&digest=" + filter : ""}`), api("GET", "/digests")]);
  view.innerHTML = `
    <div class="row"><h1>${esc(t("History"))}</h1><span class="spacer"></span>
      <select id="f" style="width:auto" aria-label="${esc(t("Digest"))}"><option value="">${esc(t("All digests"))}</option>${digests.map((d) => `<option value="${d.id}" ${String(d.id) === filter ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>
      <button class="btn ghost danger" id="clear" ${items.length ? "" : "disabled"}>${esc(t("Clear"))}</button></div>
    <p class="lead">${esc(t("Every digest is kept here: the ones sent to Telegram and the ones that are shown only in Sift."))}</p>
    ${S.unread ? `<div class="row" style="margin-bottom:10px"><span class="hint">${esc(t("Unread digests: {n}", { n: S.unread }))}</span><button class="btn small" id="readAll">${esc(t("Mark all as read"))}</button></div>` : ""}
    <div class="list">${items.length ? items.map(histRow).join("") : `<div class="empty">${esc(t("Nothing has been sent yet."))}</div>`}</div>`;
  wireHist(view);
  const ra = $("#readAll"); if (ra) ra.onclick = (e) => busy(e.currentTarget, async () => { showUnread((await api("POST", "/history/read")).unread); viewHistory(view, null, filter); });
  const first = $(".hist.unread", view); if (first && location.hash.includes("open")) first.open = true;
  $("#f").onchange = (e) => viewHistory(view, null, e.target.value);
  $("#clear").onclick = async () => {
    if (!confirm(t("Delete the whole history? Messages in Telegram stay."))) return;
    await api("DELETE", "/history"); viewHistory(view, null, filter); toast(t("History cleared"));
  };
}

/* ================================================================ Appearance */
const FONT_LABELS = () => ({ default: t("Standard"), system: t("System"), serif: t("Classic serif"),
  readable: t("Wide and easy to read"), rounded: t("Rounded"), mono: t("Monospace") });

async function viewAppearance(view) {
  const a = S.state.settings.appearance;
  const save = debounce((patch) => saveSettings({ appearance: patch }).catch((e) => toast(e.message, true)), 350);
  const set = (k, v, persist = true) => { a[k] = v; applyAppearance(a); if (persist) save({ [k]: v }); };
  const themeCard = (k, label, bg, fg, side) => `<button type="button" class="theme-card" data-theme="${k}" aria-pressed="${a.theme === k}">
    <div class="pv" style="background:${bg}"><i style="width:26%;background:${side}"></i><i style="flex:1;background:${fg}"></i></div>${esc(label)}</button>`;

  view.innerHTML = `
    <h1>${esc(t("Appearance"))}</h1>
    <p class="lead">${esc(t("Make the panel yours. Changes apply right away and are remembered on this computer."))}</p>
    <h2>${esc(t("Theme"))}</h2>
    <div class="theme-cards">
      ${themeCard("system", t("Like the system"), "linear-gradient(90deg,#f2f3ef 50%,#14181e 50%)", "rgba(127,127,127,.35)", "rgba(127,127,127,.2)")}
      ${themeCard("light", t("Light"), "#f2f3ef", "#ffffff", "#e8eae4")}
      ${themeCard("dark", t("Dark"), "#14181e", "#1b2028", "#232a33")}
    </div>
    <h2>${esc(t("Accent colour"))}</h2>
    <div class="swatches">${ACCENTS.map((c) => `<button type="button" class="swatch" data-acc="${c}" style="background:${c}" aria-pressed="${a.accent.toLowerCase() === c}" aria-label="${c}"></button>`).join("")}
      <label class="row" style="gap:6px"><input type="color" id="accCustom" value="${esc(a.accent)}" aria-label="${esc(t("Your colour"))}"><span class="hint">${esc(t("Your colour"))}</span></label></div>
    <h2>${esc(t("Font"))}</h2>
    <div class="font-cards">${Object.keys(FONT_STACKS).map((k) => `<button type="button" class="font-card" data-font="${k}" aria-pressed="${a.font === k}">
      <span class="aa" style="font-family:${k === "default" ? "var(--serif-default)" : FONT_STACKS[k].replace(/"/g, "&quot;")}">Aa Бб</span>${esc(FONT_LABELS()[k])}</button>`).join("")}
      <button type="button" class="font-card" data-font="custom" aria-pressed="${a.font === "custom"}"><span class="aa">…</span>${esc(t("Your font"))}</button></div>
    <div class="grid2 block" style="max-width:820px">
      <label class="f" ${a.font === "custom" ? "" : "hidden"}><span>${esc(t("Font name"))}</span><input type="text" id="fontName" maxlength="48" value="${esc(a.font_custom)}" placeholder="Inter, Roboto, Calibri…">
        <span class="hint">${esc(t("Any font installed on this computer. If it is not found, the standard one is used."))}</span></label>
      <label class="f"><span>${esc(t("Text size"))}: <output id="o4">${a.font_size} px</output></span><input type="range" min="12" max="20" step="1" id="fsize" value="${a.font_size}">
        <span class="hint">${esc(t("Headings, menus and buttons grow or shrink together with the text."))}</span></label>
    </div>
    <h2>${esc(t("Background picture"))}</h2>
    ${a.background ? `<div class="bgthumb" data-media-bg="/media/background?v=${a.background_version}"><div class="mini"><b>${esc(t("Evening summary"))}</b><br>${esc(t("How panels look over it"))}</div></div>` : ""}
    <div class="drop narrow" id="drop" tabindex="0" role="button">${esc(a.background ? t("Drop another picture here or click to choose") : t("Drop a picture here or click to choose"))}<br><span class="hint">${esc(t("JPG, PNG, WebP or GIF, up to 15 MB. It stays on this computer."))}</span></div>
    <input type="file" id="file" accept="image/jpeg,image/png,image/webp,image/gif" hidden>
    ${a.background ? `<div class="grid2 block" style="max-width:820px">
      <label class="f"><span>${esc(t("Calm the picture"))}: <output id="o1">${Math.round(a.bg_dim * 100)}%</output></span><input type="range" min="0" max="0.9" step="0.05" id="dim" value="${a.bg_dim}"><span class="hint">${esc(t("More — softer picture, easier to read."))}</span></label>
      <label class="f"><span>${esc(t("Blur"))}: <output id="o2">${a.bg_blur}px</output></span><input type="range" min="0" max="30" step="1" id="blur" value="${a.bg_blur}"></label>
      <label class="f"><span>${esc(t("Panel opacity"))}: <output id="o3">${Math.round(a.glass * 100)}%</output></span><input type="range" min="0.3" max="1" step="0.05" id="glass" value="${a.glass}"><span class="hint">${esc(t("Less — the picture shows through cards and menus."))}</span></label>
    </div><button class="btn danger" id="rmBg">${esc(t("Remove picture"))}</button>` : ""}`;

  $$("[data-theme]", view).forEach((b) => b.onclick = () => { set("theme", b.dataset.theme); renderSide(); viewAppearance(view); });
  $$("[data-acc]", view).forEach((b) => b.onclick = () => { set("accent", b.dataset.acc); viewAppearance(view); });
  $("#accCustom").oninput = (e) => set("accent", e.target.value);
  $$("[data-font]", view).forEach((b) => b.onclick = () => { set("font", b.dataset.font); viewAppearance(view); });
  const fname = $("#fontName");
  if (fname) fname.oninput = () => { const v = fname.value.replace(/[^\p{L}\p{N}_ .-]/gu, ""); set("font_custom", v); };
  $("#fsize").oninput = (e) => { set("font_size", +e.target.value); $("#o4").textContent = `${e.target.value} px`; };
  const file = $("#file"), drop = $("#drop");
  const upload = async (f) => {
    if (!f) return;
    if (f.size > 15 * 1024 * 1024) return toast(t("File is too large (max {mb} MB)", { mb: 15 }), true);
    drop.classList.add("over");
    drop.textContent = t("Uploading…");
    try {
      S.state.settings = await api("POST", "/appearance/background", undefined, f);
      Object.assign(a, S.state.settings.appearance);
      applyAppearance(a);
      viewAppearance(view);
      toast(t("Background set"));
    } catch (e) { toast(e.message, true); viewAppearance(view); }
  };
  drop.onclick = () => file.click();
  drop.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); } };
  file.onchange = () => upload(file.files[0]);
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => { e.preventDefault(); upload(e.dataTransfer.files[0]); };
  const slider = (id, key, out, fmt) => { const s = $(id); if (s) s.oninput = () => { set(key, +s.value); $(out).textContent = fmt(+s.value); }; };
  slider("#dim", "bg_dim", "#o1", (v) => `${Math.round(v * 100)}%`);
  slider("#blur", "bg_blur", "#o2", (v) => `${v}px`);
  slider("#glass", "glass", "#o3", (v) => `${Math.round(v * 100)}%`);
  const rm = $("#rmBg");
  if (rm) rm.onclick = () => busy(rm, async () => {
    S.state.settings = await api("DELETE", "/appearance/background");
    Object.assign(a, S.state.settings.appearance);
    applyAppearance(a); viewAppearance(view);
  });
}

/* ================================================================ Settings */
async function viewSettings(view) {
  const st = structuredClone(S.state.settings);
  const P = S.state.providers;
  const L = st.llm;
  const SP = st.speech;
  const draft = { llm: { ...L, api_key: "" }, speech: { ...SP, api_key: "" } };
  view.innerHTML = `
    <h1>${esc(t("Settings"))}</h1>
    <p class="lead">${esc(t("General program options. Each digest has its own settings on its page."))}</p>

    <h2>${esc(t("General"))}</h2>
    <div class="grid2">
      <label class="f"><span>${esc(t("Interface language"))}</span><select id="lang">${Object.entries(S.state.languages).map(([k, v]) => `<option value="${k}" ${k === LANG ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>
        <span class="hint">${esc(t("Also used for digest labels and Telegram commands."))}</span></label>
      <label class="f"><span>${esc(t("Time zone"))}</span><input type="text" id="tz" list="tzl" value="${esc(st.general.timezone)}"><datalist id="tzl">${zoneOptions()}</datalist><span class="hint">${esc(t("Start typing a city or region, e.g. Berlin, Moscow, New York."))}</span></label>
      <label class="f"><span>${esc(t("Catch up a missed delivery within, min"))}</span><input type="number" min="5" max="720" id="grace" value="${st.general.grace_minutes}">
        <span class="hint">${esc(t("If the computer was asleep at the scheduled time."))}</span></label>
    </div>

    <h2>${esc(t("AI for summaries"))}</h2>
    <div class="providers" id="prov">${Object.entries(P).map(([k, p]) => `<div class="prov-wrap"><button type="button" class="prov" data-p="${k}" aria-pressed="${L.provider === k}">${esc(t(p.label))}<small>${esc(k === "none" ? t("free, no summaries") : k === "ollama" ? t("on your computer") : p.needs_key ? t("API key needed") : t("your own address"))}</small></button>
      <button type="button" class="prov-i" data-info="${k}" aria-label="${esc(t("About {name}", { name: t(p.label) }))}" title="${esc(t("About {name}", { name: t(p.label) }))}">i</button></div>`).join("")}</div>
    <div id="llmBox" class="grid2"></div>
    <div class="row"><button class="btn" id="llmTest">${esc(t("Test connection"))}</button><span class="hint" id="llmRes"></span></div>

    <h2>${esc(t("Voice messages and video notes"))}</h2>
    <p class="hint" style="margin-top:-4px">${esc(t("Sift can turn recordings into text so they get into digests. It is switched on per chat: Chats → Filters."))}</p>
    <div id="spNow"></div>
    <div class="grid2">
      <label class="f"><span>${esc(t("How to transcribe"))}</span><select id="spMode">${[["auto", t("Automatically (recommended)")], ["telegram", t("Only with Telegram Premium")], ["service", t("Always with a speech service")], ["off", t("Do not transcribe")]].map(([v, l]) => `<option value="${v}" ${SP.mode === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <span class="hint" id="spModeHint"></span></label>
      <div></div>
    </div>
    <div id="spBox" class="grid2"></div>
    <div class="grid2">
      <label class="f"><span>${esc(t("Skip recordings longer than, min"))}</span><input type="number" min="1" max="30" id="spMax" value="${SP.max_minutes}"></label>
      <label class="f"><span>${esc(t("At most per digest"))}</span><input type="number" min="0" max="200" id="spPer" value="${SP.max_per_digest}">
        <span class="hint">${esc(t("The most popular recordings go first. Each one is transcribed only once."))}</span></label>
    </div>

    <h2>${esc(t("Collecting messages"))}</h2>
    <div class="grid2">
      <label class="f"><span>${esc(t("Check for new messages every, min"))}</span><input type="number" min="1" max="720" id="poll" value="${st.collect.poll_minutes}"></label>
      <label class="f"><span>${esc(t("Keep messages, days"))}</span><input type="number" min="1" max="90" id="ret" value="${st.collect.retention_days}">
        <span class="hint">${esc(t("Older ones are removed from the local database."))}</span></label>
      <label class="f"><span>${esc(t("Max messages per chat per pass"))}</span><input type="number" min="100" max="20000" id="maxpc" value="${st.collect.max_per_chat}"></label>
      <div style="padding-top:22px"><label class="check"><input type="checkbox" id="mread" ${st.collect.mark_as_read ? "checked" : ""}><span>${esc(t("Mark as read"))}<small>${esc(t("After collecting, the chat is marked read in your Telegram"))}</small></span></label></div>
    </div>

    <h2>${esc(t("Commands in Telegram"))}</h2>
    <label class="check"><input type="checkbox" id="cmdOn" ${st.telegram.commands_enabled ? "checked" : ""}><span>${esc(t("Accept commands"))}<small>${esc(t("/list, /now 1, /pause, /status — quick actions from your phone"))}</small></span></label>
    <label class="f narrow"><span>${esc(t("Accept commands from"))}</span><input type="text" id="cmdChat" value="${esc(st.telegram.command_chat)}" placeholder="me">
      <span class="hint">${esc(t("“me” — your Saved Messages. If the program runs on a separate number — your main account's @username."))}</span></label>

    <h2>${esc(t("Panel"))}</h2>
    <div class="grid2">
      <label class="f"><span>${esc(t("Access"))}</span><select id="host"><option value="127.0.0.1" ${st.web.host === "127.0.0.1" ? "selected" : ""}>${esc(t("This computer only"))}</option><option value="0.0.0.0" ${st.web.host === "0.0.0.0" ? "selected" : ""}>${esc(t("Local network too"))}</option></select></label>
      <label class="f"><span>${esc(t("Port"))}</span><input type="number" id="port" min="1024" max="65535" value="${st.web.port}"></label>
      <label class="f"><span>${esc(t("Panel password"))}</span><input type="password" id="wpw" placeholder="${esc(st.web.password_set ? t("set — leave empty to keep") : t("not set"))}" autocomplete="new-password">
        ${st.web.password_set ? `<label class="check" style="margin-top:6px"><input type="checkbox" id="wpwClear"><span>${esc(t("Remove password"))}</span></label>` : ""}</label>
      <div style="padding-top:22px"><label class="check"><input type="checkbox" id="obr" ${st.web.open_browser ? "checked" : ""}><span>${esc(t("Open the panel on start"))}</span></label></div>
    </div>
    <p class="hint">${esc(t("Access and port apply after a restart. Network access always requires a password."))} ${esc(t("Password: at least 8 characters."))}</p>

    <h2>${esc(t("Updates"))}</h2>
    <div id="updBox"></div>

    <div class="savebar"><button class="btn primary" id="saveS">${esc(t("Save settings"))}</button></div>`;

  function renderUpdates() {
    const u = S.state.update;
    const status = u.mode === "off" ? (u.repo ? `<span class="badge">${esc(t(u.reason))}</span>` : "")
      : u.error ? `<span class="badge bad">${esc(t(u.error, u.error_params))}</span>`
      : u.available ? `<span class="badge amber">${esc(t("Update {v} is available", { v: u.latest }))}</span>`
      : u.checked_at ? `<span class="badge ok">${esc(t("You have the latest version"))}</span>` : "";
    $("#updBox").innerHTML = `
      <p>${esc(t("Installed version: {v}", { v: u.current }))} ${status}</p>
      <p class="hint">${esc(u.checked_at ? t("Last check: {when}", { when: fmtTs(u.checked_at) }) : t("Not checked yet"))}${u.mode !== "off" ? " " + esc(u.mode === "git" ? t("Updates through git pull.") : t("Updates by downloading the release from GitHub.")) : ""}</p>
      ${u.repo ? `<p>${esc(t("Updates come from"))} <a href="https://github.com/${esc(u.repo)}" target="_blank" rel="noopener"><b>${esc(u.repo)}</b></a>
          <span class="hint">${esc(t({ "built-in": "built into the program", git: "found automatically", settings: "chosen by you" }[u.repo_source] || ""))}</span></p>`
        : `<div class="callout"><b>${esc(t("No update source yet"))}</b><p>${esc(t("Paste the link to the Sift page on GitHub — that is all."))}</p>
          <div class="row"><input type="text" id="updQuick" placeholder="https://github.com/…/sift" style="flex:1 1 260px;min-width:0"><button class="btn primary" id="updConnect">${esc(t("Connect"))}</button></div></div>`}
      <details ${u.repo_source === "settings" ? "open" : ""} style="margin:8px 0 14px"><summary class="hint">${esc(t("Use another repository"))}</summary>
        <div class="grid2" style="margin-top:10px">
        <label class="f"><span>${esc(t("Update source (GitHub repository)"))}</span><input type="text" id="updRepo" value="${esc(st.updates.repo)}" placeholder="${esc(u.repo || "owner/sift")}">
          <span class="hint">${esc(t("owner/name or a GitHub link. Leave empty to use the source found automatically."))}</span>
          <span class="hint" style="color:var(--rust)">${esc(t("Updates install code from this repository on your computer. Use only the official Sift repository or one you trust — never one someone sent you."))}</span></label>
        <div style="padding-top:22px"><label class="check"><input type="checkbox" id="updAuto" ${st.updates.auto_check ? "checked" : ""}><span>${esc(t("Check for updates automatically"))}<small>${esc(t("At start and every 12 hours. Only the version number is requested from GitHub."))}</small></span></label></div>
      </div></details>
      <div class="row"><button class="btn" id="updCheck" ${u.mode === "off" && !u.repo ? "disabled" : ""}>${esc(t("Check now"))}</button>
        ${u.available && u.mode !== "off" ? `<button class="btn amber" id="updGo">${esc(t("Install {v}", { v: u.latest }))}</button>` : ""}</div>`;
    $("#updCheck").onclick = (e) => busy(e.currentTarget, async () => {
      S.state.update = await api("POST", "/update/check");
      renderUpdates(); renderUpdateBanner();
      if (!S.state.update.error && !S.state.update.available) toast(t("You have the latest version"));
    });
    const go = $("#updGo"); if (go) go.onclick = () => updateDialog(true);
    const conn = $("#updConnect"); if (conn) conn.onclick = (e) => busy(e.currentTarget, async () => {
      const repo = $("#updQuick").value.trim();
      if (!repo) return $("#updQuick").focus();
      S.state.settings = await api("PUT", "/settings", { updates: { repo } });
      st.updates.repo = S.state.settings.updates.repo;
      S.state.update = await api("POST", "/update/check");
      renderUpdates(); renderUpdateBanner();
      toast(S.state.update.error ? t(S.state.update.error, S.state.update.error_params) : t("Connected"), !!S.state.update.error);
    });
  }
  renderUpdates();

  function renderLLM() {
    const p = P[draft.llm.provider];
    const box = $("#llmBox");
    if (draft.llm.provider === "none") {
      box.innerHTML = `<p class="hint" style="grid-column:1/-1">${esc(t("The digest is built from the most popular messages; the first sentence of each becomes its title. Connect an AI to get real summaries."))}</p>`;
      return;
    }
    const keyHint = {
      anthropic: t("Key: console.anthropic.com → API Keys"), openai: t("Key: platform.openai.com → API keys"),
      openrouter: t("Key: openrouter.ai → Keys. Model as provider/model"), ollama: t("Install Ollama and download a model: ollama pull <model>"),
      custom: t("Any service with an OpenAI-compatible /chat/completions"),
    }[draft.llm.provider];
    box.innerHTML = `
      ${p.needs_key || draft.llm.provider === "custom" ? `<label class="f"><span>${esc(t("API key"))}</span><input type="password" id="lkey" autocomplete="off" placeholder="${esc(L.api_key_set && L.provider === draft.llm.provider ? t("saved — leave empty to keep") : t("paste the key"))}"><span class="hint">${esc(keyHint)}</span></label>` : `<p class="hint">${esc(keyHint)}</p>`}
      <label class="f"><span>${esc(t("Model"))}</span><input type="text" id="lmodel" value="${esc(draft.llm.model)}" placeholder="${esc(p.model || t("model name"))}"></label>
      <label class="f"><span>${esc(t("API address"))}</span><input type="text" id="lurl" value="${esc(draft.llm.base_url)}" placeholder="${esc(p.base_url || "https://…/v1")}"><span class="hint">${esc(t("Empty — the service's standard address."))}</span></label>
      <label class="f"><span>${esc(t("Creativity"))}: <output id="tOut">${draft.llm.temperature}</output></span><input type="range" min="0" max="1" step="0.1" id="ltemp" value="${draft.llm.temperature}"><span class="hint">${esc(t("Lower — more precise and dry, higher — freer."))}</span></label>
      <label class="f"><span>${esc(t("Messages given to the AI"))}</span><input type="number" id="lcand" min="10" max="200" value="${draft.llm.max_candidates}"><span class="hint">${esc(t("More — better selection, but a pricier request."))}</span></label>`;
    const k = $("#lkey"); if (k) k.oninput = () => draft.llm.api_key = k.value.trim();
    $("#lmodel").oninput = (e) => draft.llm.model = e.target.value.trim();
    $("#lurl").oninput = (e) => draft.llm.base_url = e.target.value.trim();
    $("#ltemp").oninput = (e) => { draft.llm.temperature = +e.target.value; $("#tOut").textContent = e.target.value; };
    $("#lcand").oninput = (e) => draft.llm.max_candidates = +e.target.value;
  }
  renderLLM();
  $$("[data-info]", view).forEach((b) => b.onclick = (e) => { e.stopPropagation(); providerInfo(b.dataset.info); });
  $$("#prov .prov").forEach((b) => b.onclick = () => {
    if (draft.llm.provider !== b.dataset.p) { draft.llm.model = b.dataset.p === L.provider ? L.model : ""; draft.llm.base_url = ""; draft.llm.api_key = ""; }
    draft.llm.provider = b.dataset.p;
    $$("#prov .prov").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    $("#llmRes").textContent = "";
    renderLLM();
  });
  $("#llmTest").onclick = (e) => busy(e.currentTarget, async () => {
    $("#llmRes").textContent = "";
    const r = await api("POST", "/llm/test", draft.llm);
    $("#llmRes").textContent = t("Works. The model said: “{a}”", { a: r.answer });
  });
  function renderSpeech() {
    const d = draft.speech;
    const sp = S.state.speech || {};
    const PP = S.state.speech_providers || {};
    $("#spNow").innerHTML = `<div class="callout ${sp.premium ? "ok" : ""}" style="margin-bottom:14px"><p style="margin:0">${esc(sp.premium
      ? t("Your account has Telegram Premium: Telegram transcribes recordings itself, free and without limits. A speech service is not needed.")
      : t("Your account has no Telegram Premium. Telegram gives free accounts only about two transcriptions a week, so Sift uses a speech service instead, for example OpenAI. It is paid per minute of audio (a few voice messages a day cost cents), and the recordings are sent to that service."))}</p></div>`;
    $("#spModeHint").textContent = {
      auto: t("Premium → Telegram; without Premium → the speech service below, if it is set up."),
      telegram: t("Nothing is sent anywhere else. Without Premium recordings are skipped."),
      service: t("Always use the service below, even with Premium."),
      off: t("Recordings are skipped in every chat."),
    }[d.mode];
    const need = d.mode === "service" || (d.mode === "auto" && !sp.premium);
    const p = PP[d.provider] || {};
    $("#spBox").innerHTML = d.mode === "off" || d.mode === "telegram" ? "" : `
      <label class="f"><span>${esc(t("Speech service"))}</span><select id="spProv">${Object.entries(PP).map(([k, v]) => `<option value="${k}" ${d.provider === k ? "selected" : ""}>${esc(t(v.label))}</option>`).join("")}</select>
        <span class="hint">${esc(need ? t("Used for your account right now.") : t("Used only if Premium ends."))}</span></label>
      <label class="f"><span>${esc(t("API key"))}</span><input type="password" id="spKey" autocomplete="off" placeholder="${esc(SP.api_key_set && SP.provider === d.provider ? t("saved — leave empty to keep") : t("paste the key"))}">
        <span class="hint">${esc(d.provider === "openai" ? t("An OpenAI key from platform.openai.com. It can be the same key as for summaries.") : t("Not needed if your service runs without a key."))}</span></label>
      <label class="f"><span>${esc(t("Model"))}</span><input type="text" id="spModel" value="${esc(d.model)}" placeholder="${esc(p.model || "")}"></label>
      <label class="f"><span>${esc(t("API address"))}</span><input type="text" id="spUrl" value="${esc(d.base_url)}" placeholder="${esc(p.base_url || "https://…/v1")}"><span class="hint">${esc(t("Any service with an OpenAI-compatible /audio/transcriptions address works, including one on your own computer."))}</span></label>`;
    const pv = $("#spProv"); if (pv) pv.onchange = () => { d.provider = pv.value; d.model = ""; d.base_url = ""; renderSpeech(); };
    const k = $("#spKey"); if (k) k.oninput = () => d.api_key = k.value.trim();
    const m = $("#spModel"); if (m) m.oninput = () => d.model = m.value.trim();
    const u = $("#spUrl"); if (u) u.oninput = () => d.base_url = u.value.trim();
  }
  $("#spMode").onchange = (e) => { draft.speech.mode = e.target.value; renderSpeech(); };
  renderSpeech();

  $("#saveS").onclick = (e) => busy(e.currentTarget, async () => {
    const lang = $("#lang").value;
    const patch = {
      llm: { ...draft.llm, clear_api_key: draft.llm.provider !== L.provider && !draft.llm.api_key },
      speech: { mode: draft.speech.mode, provider: draft.speech.provider, api_key: draft.speech.api_key, model: draft.speech.model,
        base_url: draft.speech.base_url, max_minutes: +$("#spMax").value, max_per_digest: +$("#spPer").value,
        clear_api_key: draft.speech.provider !== SP.provider && !draft.speech.api_key },
      collect: { poll_minutes: +$("#poll").value, retention_days: +$("#ret").value, max_per_chat: +$("#maxpc").value, mark_as_read: $("#mread").checked },
      general: { language: lang, timezone: $("#tz").value.trim(), grace_minutes: +$("#grace").value },
      telegram: { commands_enabled: $("#cmdOn").checked, command_chat: $("#cmdChat").value.trim() || "me" },
      web: { host: $("#host").value, port: +$("#port").value, open_browser: $("#obr").checked, password: $("#wpw").value, clear_password: !!($("#wpwClear") && $("#wpwClear").checked) },
      updates: { repo: $("#updRepo").value.trim(), auto_check: $("#updAuto").checked },
    };
    const willHavePw = (st.web.password_set && !patch.web.clear_password) || !!patch.web.password;
    if (patch.web.host === "0.0.0.0" && !willHavePw) throw new Error(t("Network access requires a panel password"));
    if (patch.web.password && patch.web.password.length < 8) throw new Error(t("The panel password needs at least 8 characters"));
    await saveSettings(patch);
    setLang(lang);
    toast(t("Settings saved"));
    route(true);
  });
}

/* ---------- what each AI option is good and bad at */
const PROVIDER_INFO = () => ({
  none: { about: t("Sift picks the most popular messages by itself, without summaries."),
    pros: [t("Free"), t("Nothing leaves your computer"), t("Works right away, nothing to set up")],
    cons: [t("No summaries and no merging of similar news"), t("No topics, tone or translation"), t("Hidden ads without markers are not recognised")],
    cost: t("Free"), privacy: t("Messages stay on your computer."), best: t("Trying Sift out and very private chats") },
  anthropic: { about: t("Claude models made by Anthropic."),
    pros: [t("Excellent summaries and explanations"), t("Strong at code, maths and long texts"), t("Follows your style wishes well")],
    cons: [t("Needs an API key and a payment card"), t("Paid per use")],
    cost: t("Pay per use. A daily digest usually costs little; the price depends on the model and the number of messages."),
    privacy: t("The text of the selected messages is sent to Anthropic."), best: t("Best quality, studying, code") },
  openai: { about: t("GPT models made by OpenAI."),
    pros: [t("High quality"), t("Many models to choose from"), t("Handy if you already have an OpenAI account")],
    cons: [t("Needs an API key and a payment card"), t("Paid per use")],
    cost: t("Pay per use. A daily digest usually costs little; the price depends on the model and the number of messages."),
    privacy: t("The text of the selected messages is sent to OpenAI."), best: t("Best quality, if you already use OpenAI") },
  openrouter: { about: t("One key for hundreds of models from different companies."),
    pros: [t("Easy to switch and compare models"), t("Cheap and sometimes free models"), t("One account and one bill")],
    cons: [t("Quality depends on the chosen model"), t("Free models can be slow or limited")],
    cost: t("Depends on the model: from free to the price of the original provider."),
    privacy: t("The text goes to OpenRouter and to the company behind the chosen model."), best: t("Trying different models and saving money") },
  ollama: { about: t("Runs an open model right on your computer."),
    pros: [t("Free"), t("Fully private"), t("Works without the internet")],
    cons: [t("Needs a fairly powerful computer — more memory means better models"), t("Weaker than cloud models on hard questions"), t("Install Ollama and download a model first")],
    cost: t("Free — it uses your computer's power."), privacy: t("Messages never leave your computer."), best: t("Privacy and zero cost on a strong computer") },
  custom: { about: t("Any service with an OpenAI-compatible API: LM Studio, a company server, other cloud providers."),
    pros: [t("Use what you already have"), t("Works with local servers too")],
    cons: [t("You need the address and the model name"), t("Check the provider's privacy terms")],
    cost: t("Depends on the provider."), privacy: t("Depends on where the server is."), best: t("Your own or a company server") },
});

function providerInfo(key) {
  const info = PROVIDER_INFO()[key];
  const p = S.state.providers[key];
  if (!info || !p) return;
  let dlg = $("#provDlg");
  if (!dlg) { dlg = document.createElement("dialog"); dlg.id = "provDlg"; dlg.className = "modal"; document.body.append(dlg); }
  const list = (items, cls) => `<ul class="${cls}">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  dlg.innerHTML = `<h2>${esc(t(p.label))}</h2><p>${esc(info.about)}</p>
    <div class="procon"><div><h3>${esc(t("Good"))}</h3>${list(info.pros, "pros")}</div><div><h3>${esc(t("Keep in mind"))}</h3>${list(info.cons, "cons")}</div></div>
    <dl class="facts"><dt>${esc(t("Cost"))}</dt><dd>${esc(info.cost)}</dd><dt>${esc(t("Privacy"))}</dt><dd>${esc(info.privacy)}</dd><dt>${esc(t("Best for"))}</dt><dd>${esc(info.best)}</dd></dl>
    <div class="row"><button class="btn primary" id="provPick">${esc(t("Choose this one"))}</button><button class="btn ghost" id="provClose">${esc(t("Close"))}</button></div>`;
  $("#provClose").onclick = () => dlg.close();
  $("#provPick").onclick = () => { dlg.close(); const card = $(`#prov .prov[data-p="${key}"]`); if (card) card.click(); };
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  dlg.showModal();
}

/* ================================================================ Security */
async function viewSecurity(view) {
  const s = await api("GET", "/security");
  const size = (b) => b == null ? "—" : b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1048576).toFixed(1)} MB`;
  const FILES = {
    session: [t("Telegram sign-in"), t("Full access to your account. Never share it.")],
    settings: [t("Settings and keys"), t("API hash, AI key, panel password.")],
    database: [t("Collected messages and history"), t("Copies of messages from the chats you selected.")],
    log: [t("Work log"), t("Technical messages, no message texts.")],
    avatar: [t("Your profile photo"), t("Shown in the corner of the panel.")],
    background: [t("Background picture"), t("Your appearance settings.")],
  };
  const sess = s.files.find((f) => f.kind === "session");
  const tg = s.telegram;
  const checks = [];
  if (s.panel.blocked) checks.push(["bad", t("Network access to the panel was blocked"), t("Set a panel password in Settings, then restart the program.")]);
  else if (s.panel.local_only) checks.push(["ok", t("The panel opens only on this computer"), t("Nobody on your network can reach it.")]);
  else checks.push(["warn", t("The panel is open to your network"), t("Protected by a password. Prefer “This computer only” if you don't need it.")]);
  checks.push(["ok", t("Only you can open the panel"), t("It needs a secret key that only the Sift shortcut has, so other users and programs on this computer cannot use it.")]);
  if (tg.state === "ready") checks.push(["ok", t("Signed in as {name}", { name: tg.me.name + (tg.me.username ? " (@" + tg.me.username + ")" : "") }), t("You can end this session any time: Telegram → Settings → Devices → “Sift”.")]);
  else checks.push(["info", t("Not signed in to Telegram"), t("Nothing can be read or sent yet.")]);
  if (sess && sess.exists) checks.push(sess.private ? ["ok", t("The sign-in file is private"), t("Only your user on this computer can read it.")]
    : ["bad", t("Other users of this computer can read the sign-in file"), t("Press “Fix permissions” below.")]);
  if (s.llm.provider === "none") checks.push(["ok", t("Messages never leave this computer"), t("No AI is used.")]);
  else if (!s.llm.cloud) checks.push(["ok", t("The AI runs locally"), t("Messages stay on this computer.")]);
  else checks.push(["warn", t("Selected messages are sent to {who} to write summaries", { who: t(s.llm.label) }), t("Fine for public channels. For work or private chats consider Ollama (local) or no AI.")]);
  checks.push(["info", t("Keys are stored only in settings.json"), t("They are never shown in the browser after saving.")]);
  if (s.updates.repo) checks.push(["info", t("Updates come only from {repo} on GitHub", { repo: s.updates.repo }), s.updates.auto_check ? t("The program asks GitHub for the latest version number; nothing about you is sent.") : t("Automatic checks are off.")]);
  const needFix = s.files.some((f) => f.exists && f.private === false);

  view.innerHTML = `
    <h1>${esc(t("Security"))}</h1>
    <p class="lead">${esc(t("What Sift stores, where it is, and how to keep your account safe."))}</p>

    <div class="callout"><b>${esc(t("Never give anyone"))}</b>
      <div class="never">
        <div><b>${esc(t("The data folder"))}</b>${esc(t("and especially telegram.session — it is a key to your account"))}</div>
        <div><b>${esc(t("Login codes"))}</b>${esc(t("Telegram never asks for them. Whoever asks is a scammer"))}</div>
        <div><b>${esc(t("Your cloud password"))}</b>${esc(t("the 2FA password of your Telegram account"))}</div>
        <div><b>${esc(t("API hash and AI keys"))}</b>${esc(t("they can be abused in your name"))}</div>
      </div>
      <p class="hint" style="margin:8px 0 0">${esc(t("Sharing the program itself (the code) is safe — your data is not inside it."))}</p></div>

    <h2>${esc(t("Checks"))}</h2>
    <div class="checks">${checks.map(([k, title, sub]) => `<div class="c"><span class="ic ${k}">${{ ok: "✓", warn: "!", bad: "!", info: "i" }[k]}</span><div>${esc(title)}<small>${esc(sub)}</small></div><span></span></div>`).join("")}</div>
    ${needFix ? `<div class="row" style="margin-top:12px"><button class="btn primary" id="fix">${esc(t("Fix permissions"))}</button></div>` : ""}

    <h2>${esc(t("What is stored"))}</h2>
    <div class="row" style="margin-bottom:10px"><span class="hint">${esc(t("Data folder:"))}</span> <code id="dpath">${esc(s.data_dir)}</code>
      <button class="btn small" id="copy">${esc(t("Copy path"))}</button></div>
    <table class="t"><thead><tr><th>${esc(t("What"))}</th><th>${esc(t("File"))}</th><th class="num">${esc(t("Size"))}</th><th>${esc(t("Changed"))}</th><th>${esc(t("Private"))}</th></tr></thead><tbody>
      ${s.files.filter((f) => f.exists).map((f) => `<tr><td><b>${esc(FILES[f.kind][0])}</b><br><span class="hint">${esc(FILES[f.kind][1])}</span></td>
        <td><code>${esc(f.path.split(/[\\/]/).pop())}</code></td><td class="num">${size(f.size)}</td><td>${esc(fmtTs(f.mtime))}</td>
        <td>${f.private ? `<span class="badge ok">${esc(t("yes"))}</span>` : `<span class="badge bad">${esc(t("no"))}</span>`}</td></tr>`).join("")}
    </tbody></table>

    <h2>${esc(t("Collected messages"))}</h2>
    <p>${esc(s.messages.count ? t("{n} messages from {c} chats, the oldest from {d}. They are deleted automatically after the retention period in Settings.", { n: s.messages.count, c: s.messages.chats, d: fmtTs(s.messages.oldest_ts) }) : t("No messages are stored right now."))}</p>
    <div class="row"><button class="btn danger" id="wipe" ${s.messages.count ? "" : "disabled"}>${esc(t("Delete collected messages"))}</button>
      ${tg.state === "ready" ? `<a class="btn" href="#/account">${esc(t("Sign out of Telegram"))}</a>` : ""}</div>

    <h2>${esc(t("Why it is safe"))}</h2>
    <ul class="help-body" style="padding-left:20px">
      <li>${esc(t("Everything runs on your computer. There is no Sift server and no telemetry."))}</li>
      <li>${esc(t("It signs in like the official apps, through Telegram's own API, and only reads chats you selected."))}</li>
      <li>${esc(t("The code is open — anyone can check what it does."))}</li>
      <li>${esc(t("The panel is protected against requests from other websites and is local-only by default."))}</li>
    </ul>

    <h2>${esc(t("If you think something leaked"))}</h2>
    <ol class="help-body" style="padding-left:22px">
      <li>${esc(t("In Telegram: Settings → Devices → end the “Sift” session (or all other sessions)."))}</li>
      <li>${esc(t("Delete the telegram.session file from the data folder."))}</li>
      <li>${esc(t("Change your Telegram cloud password and revoke AI keys in the provider's console."))}</li>
      <li>${esc(t("Sign in again on the Account page."))}</li>
    </ol>
    <h2>${esc(t("Panel sessions"))}</h2>
    <p>${esc(t("Every browser window you opened Sift in stays signed in for up to 30 days. Sign them all out if you used Sift on a computer that is not yours."))}</p>
    <div class="row"><button class="btn" id="endAll">${esc(t("Sign out of the panel everywhere"))}</button></div>`;
  $("#endAll").onclick = (e) => busy(e.currentTarget, async () => {
    setSession((await api("POST", "/sessions/end")).session);
    toast(t("All other panel sessions are signed out"));
  });

  const fix = $("#fix");
  if (fix) fix.onclick = () => busy(fix, async () => { await api("POST", "/security/fix-permissions"); toast(t("Permissions fixed")); viewSecurity(view); });
  $("#copy").onclick = async () => {
    try { await navigator.clipboard.writeText(s.data_dir); toast(t("Copied")); }
    catch { const r = document.createRange(); r.selectNodeContents($("#dpath")); getSelection().removeAllRanges(); getSelection().addRange(r); }
  };
  $("#wipe").onclick = (e) => {
    if (!confirm(t("Delete all collected messages? Digests will be built from new messages only."))) return;
    busy(e.currentTarget, async () => { const r = await api("POST", "/security/clear-messages"); toast(t("Deleted: {n}", { n: r.deleted })); viewSecurity(view); });
  };
}

/* ================================================================ Help */
async function viewHelp(view) {
  const sections = loc().help || LOCALES.en.help;
  view.innerHTML = `
    <h1>${esc(t("How it works"))}</h1>
    <p class="lead">${esc(t("What Sift is, how to set it up and how to get the most out of it."))}</p>
    <div class="help">
      <nav class="help-toc" aria-label="${esc(t("Contents"))}">${sections.map((s) => `<a href="#/help" data-to="${s.id}">${esc(s.title)}</a>`).join("")}</nav>
      <article class="help-body">${sections.map((s) => `<h2 id="h-${s.id}">${esc(s.title)}</h2>${s.html}`).join("")}</article>
    </div>`;
  $$("[data-to]", view).forEach((a) => a.onclick = (e) => { e.preventDefault(); $("#h-" + a.dataset.to).scrollIntoView({ behavior: "smooth" }); });
}

/* ================================================================ Account */
async function viewAccount(view) {
  const tg = S.state.telegram;
  const st = tg.state;
  if (st === "ready") {
    const initials = (tg.me.name || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
    view.innerHTML = `
      <h1>${esc(t("Telegram account"))}</h1>
      <div class="row" style="gap:16px;margin:10px 0 22px">
        <span class="avatar big">${tg.me.avatar ? `<img data-media="/media/avatar?v=${Date.now() >> 16}" alt="">` : esc(initials)}</span>
        <div><b style="font-size:20px">${esc(tg.me.name)}</b><div class="hint">${tg.me.username ? "@" + esc(tg.me.username) : ""}${tg.me.phone ? " · +" + esc(tg.me.phone) : ""}</div>
        <span class="badge ok">${esc(t("Connected"))}</span></div>
      </div>
      <p class="lead">${esc(t("The program reads your channels and groups like a regular Telegram app and sends digests on your behalf."))}</p>
      <div class="row"><button class="btn" id="rc">${esc(t("Refresh chat list"))}</button>
        <a class="btn" href="#/digests">${esc(t("Set up digests"))}</a><a class="btn" href="#/security">${esc(t("Security"))}</a>
        <span class="spacer"></span><button class="btn danger" id="lo">${esc(t("Sign out"))}</button></div>`;
    $("#rc").onclick = (e) => busy(e.currentTarget, async () => { const c = await api("POST", "/chats/refresh"); toast(t("Chats found: {n}", { n: c.length })); });
    $("#lo").onclick = (e) => {
      if (!confirm(t("Sign out of the account? Digests stop until you sign in again."))) return;
      busy(e.currentTarget, async () => { await api("POST", "/telegram/logout"); route(true); });
    };
    return;
  }
  const order = { no_api: 0, need_login: 1, code_sent: 1, need_password: 2 };
  const at = st === "error" ? (S.state.settings.telegram.api_id ? 1 : 0) : order[st];
  const cls = (i) => (i < at ? "done" : i === at ? "cur" : "todo");
  if (st === "code_sent") S.loginMethod = "phone";
  const method = S.loginMethod || "qr";
  const apiFields = (id) => `<form id="fApi" class="narrow"><label class="f"><span>API ID</span><input type="text" id="aid" inputmode="numeric" required autocomplete="off" value="${esc(id)}"></label>
      <label class="f"><span>API Hash</span><input type="password" id="ahash" required autocomplete="off"></label>
      <p class="hint">${esc(t("Tip: copy the whole block with both values and paste it into either field — Sift finds api_id and api_hash by itself."))}</p>
      <button class="btn primary">${esc(t("Save keys"))}</button></form>`;
  const phoneBlock = st === "code_sent"
    ? `<p class="hint">${esc(t("The code arrived in Telegram on another device (the “Telegram” chat) or by SMS. Type it only here — never send it to anyone."))}</p>
       <form id="fCode" class="narrow"><label class="f"><span>${esc(t("Code"))}</span><input type="text" id="code" inputmode="numeric" autocomplete="one-time-code" required></label>
       <div class="row"><button class="btn primary">${esc(t("Sign in"))}</button><button type="button" class="btn ghost" id="again">${esc(t("Another number"))}</button></div></form>`
    : `<p class="hint">${esc(t("Your main account or a separate one (e.g. on a virtual number). A separate account has to join private channels again."))}</p>
       <form id="fPhone" class="narrow"><label class="f"><span>${esc(t("Number in international format"))}</span><input type="tel" id="phone" placeholder="+49 151 2345678" required autocomplete="tel"></label>
       <button class="btn primary">${esc(t("Get the code"))}</button></form>`;
  const qrBlock = `<div class="qr-login">
      <div class="qr-plate" id="qrBox" aria-live="polite"><span class="hint">${esc(t("Preparing the code…"))}</span></div>
      <div><ol>
        <li>${esc(t("Open Telegram on your phone."))}</li>
        <li>${esc(t("Go to Settings → Devices → Link Desktop Device."))}</li>
        <li>${esc(t("Point the camera at this code."))}</li></ol>
        <p class="hint">${esc(t("The code renews itself every 30 seconds. It is drawn on this computer and never leaves it."))}</p></div></div>`;
  view.innerHTML = `
    <h1>${esc(t("Sign in to Telegram"))}</h1>
    <p class="lead">${esc(t("Sift signs in like a regular Telegram app, not a bot — so it sees the private channels and groups you are in. Everything stays on this computer."))}</p>
    ${st === "error" ? `<div class="callout bad"><b>${esc(t("Connection error"))}</b><p>${esc(t(tg.error))}</p></div>` : ""}
    <ol class="steps">
      <li class="${cls(0)}"><h3>${esc(t("App keys"))}</h3>
        ${at === 0 ? `<p>${esc(t("Telegram gives them to everyone who builds their own client. It is free and takes a minute:"))}</p>
          <ol><li>${esc(t("Open my.telegram.org and sign in with your phone number. The code arrives in the Telegram app."))}
            <div style="margin-top:6px"><a class="btn" href="https://my.telegram.org/apps" target="_blank" rel="noopener">${esc(t("Open my.telegram.org"))}</a></div></li>
          <li>${esc(t("Fill in App title (e.g. Sift Digest) and Short name (e.g. siftdigest, letters and digits, at least 5), platform — Desktop."))}</li>
          <li>${esc(t("Copy App api_id and App api_hash here."))}</li></ol>
          ${apiFields(S.state.settings.telegram.api_id)}`
        : `<p class="hint">${esc(t("Saved."))} <a href="#" id="reApi">${esc(t("Change"))}</a></p>`}</li>
      <li class="${cls(1)}"><h3>${esc(t("Sign in"))}</h3>
        ${at === 1 ? `<div class="seg" style="margin:4px 0 14px">
            <button type="button" data-m="qr" aria-pressed="${method === "qr"}">${esc(t("QR code"))}</button>
            <button type="button" data-m="phone" aria-pressed="${method === "phone"}">${esc(t("Phone number"))}</button></div>
          ${method === "qr" ? qrBlock : phoneBlock}` : at < 1 ? `<p class="hint">${esc(t("Scan a QR code with your phone or get a code by phone number."))}</p>` : ""}</li>
      <li class="${cls(2)}"><h3>${esc(t("Cloud password"))}</h3>
        ${at === 2 ? `<form id="fPw" class="narrow"><label class="f"><span>${esc(t("Two-step verification password"))}</span><input type="password" id="pw" required autocomplete="current-password"></label>
          <button class="btn primary">${esc(t("Sign in"))}</button></form>` : `<p class="hint">${esc(t("Only if two-step verification is enabled."))}</p>`}</li>
    </ol>`;
  const on = (id, fn) => { const f = $(id); if (f) f.onsubmit = (e) => { e.preventDefault(); busy($("button[type=submit],button:not([type])", f), fn); }; };
  const done = async () => { toast(t("You are signed in")); await api("POST", "/chats/refresh").catch(() => {}); location.hash = "#/digests"; };
  const apiForm = () => {
    on("#fApi", async () => { await api("POST", "/telegram/api", { api_id: $("#aid").value.trim(), api_hash: $("#ahash").value.trim() }); route(true); });
    ["#aid", "#ahash"].forEach((sel) => { const el = $(sel); if (el) el.addEventListener("input", () => {
      const keys = parseApiKeys(el.value);
      if (keys.id) $("#aid").value = keys.id;
      if (keys.hash) $("#ahash").value = keys.hash;
      if (keys.id && keys.hash) toast(t("Found api_id and api_hash"));
    }); });
  };
  apiForm();
  $$("[data-m]", view).forEach((b) => b.onclick = async () => {
    S.loginMethod = b.dataset.m;
    if (b.dataset.m === "phone") await api("DELETE", "/telegram/qr").catch(() => {});
    route(true);
  });
  on("#fPhone", async () => { await api("POST", "/telegram/code", { phone: $("#phone").value }); route(true); });
  on("#fCode", async () => { const r = await api("POST", "/telegram/signin", { code: $("#code").value }); if (r.state === "ready") done(); else route(true); });
  on("#fPw", async () => { await api("POST", "/telegram/password", { password: $("#pw").value }); done(); });
  const again = $("#again"); if (again) again.onclick = () => busy(again, async () => { await api("POST", "/telegram/logout"); route(true); });
  const re = $("#reApi"); if (re) re.onclick = (e) => {
    e.preventDefault();
    const li = re.closest("li");
    li.classList.replace("done", "cur");
    li.innerHTML = `<h3>${esc(t("App keys"))}</h3>` + apiFields(S.state.settings.telegram.api_id);
    apiForm();
  };
  if ($("#qrBox")) qrLogin(done);
}

/* Pull api_id and api_hash out of whatever was pasted (e.g. the whole my.telegram.org block). */
function parseApiKeys(text) {
  const out = {};
  const hash = text.match(/\b[0-9a-f]{32}\b/i);
  if (hash) out.hash = hash[0].toLowerCase();
  const labelled = text.match(/api_id\D{0,20}(\d{4,12})/i);
  if (labelled) out.id = labelled[1];
  else if (hash) { const rest = text.replace(hash[0], " "); const num = rest.match(/\b\d{4,12}\b/); if (num) out.id = num[0]; }
  if (!hash && !labelled) return {};
  return out;
}

/* Show the sign-in QR code and follow it until the phone confirms. */
async function qrLogin(done) {
  const box = $("#qrBox");
  let shown = -1;
  const draw = (q) => {
    if (q.error) {
      box.innerHTML = `<div class="qr-msg"><p>${esc(t(q.error, q.error_params || {}))}</p><button class="btn" id="qrAgain">${esc(t("Show a new code"))}</button></div>`;
      $("#qrAgain").onclick = () => route(true);
      return false;
    }
    if (q.svg && q.version !== shown) { box.innerHTML = q.svg; $("svg", box).setAttribute("aria-label", t("QR code for signing in")); shown = q.version; }
    return true;
  };
  try {
    if (!draw(await api("POST", "/telegram/qr"))) return;
  } catch (e) {
    box.innerHTML = `<div class="qr-msg"><p>${esc(e.message)}</p><button class="btn" id="qrAgain">${esc(t("Show a new code"))}</button></div>`;
    $("#qrAgain").onclick = () => route(true);
    return;
  }
  while (document.body.contains(box)) {
    await new Promise((r) => setTimeout(r, 2000));
    if (!document.body.contains(box)) break;
    let q;
    try { q = await api("GET", "/telegram/qr"); } catch { continue; }
    if (q.state === "ready") { S.state.telegram.state = "ready"; return done(); }
    if (q.state === "need_password") { toast(t("Code scanned. Now enter your cloud password.")); return route(true); }
    if (!draw(q) || !q.active) return;
  }
}

takeCode().then(() => route());
