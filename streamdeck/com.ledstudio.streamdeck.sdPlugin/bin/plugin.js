"use strict";

const arg = (name) => process.argv[process.argv.indexOf(name) + 1];
const PREFIX = "com.ledstudio.streamdeck.";
const POLL_MS = 2000;

const contexts = new Map();
let server = { url: "", token: "" };
let state = null;
let online = false;
let busy = null;
let again = false;
let lastPoll = 0;
let blink = false;

const ws = new WebSocket(`ws://127.0.0.1:${arg("-port")}`);
const send = (msg) => ws.readyState === 1 && ws.send(JSON.stringify(msg));

ws.onopen = () => {
  send({ event: arg("-registerEvent"), uuid: arg("-pluginUUID") });
  send({ event: "getGlobalSettings", context: arg("-pluginUUID") });
};

ws.onmessage = (raw) => {
  const msg = JSON.parse(raw.data);
  const kind = (msg.action || "").replace(PREFIX, "");
  switch (msg.event) {
    case "willAppear":
      contexts.set(msg.context, { kind, action: msg.action, settings: (msg.payload && msg.payload.settings) || {}, sig: "" });
      poll(true);
      draw();
      break;
    case "willDisappear":
      contexts.delete(msg.context);
      break;
    case "didReceiveSettings":
      if (contexts.has(msg.context)) {
        contexts.get(msg.context).settings = msg.payload.settings || {};
        contexts.get(msg.context).sig = "";
        draw();
      }
      break;
    case "didReceiveGlobalSettings":
      server = { url: "", token: "", ...(msg.payload.settings || {}) };
      poll(true);
      break;
    case "propertyInspectorDidAppear":
    case "sendToPlugin":
      if (msg.event === "sendToPlugin" && msg.payload && msg.payload.refresh) poll(true).then(() => inspector(msg));
      else inspector(msg);
      break;
    case "keyDown":
      if (contexts.has(msg.context)) press(msg.context, contexts.get(msg.context));
      break;
  }
};

function inspector(msg) {
  send({
    event: "sendToPropertyInspector",
    action: msg.action,
    context: msg.context,
    payload: {
      online,
      version: state ? state.version : "",
      presets: state ? state.settings.door_presets.map((p) => p.label) : [],
      modes: state ? state.anim_modes : {},
    },
  });
}

function baseUrl() {
  let url = String(server.url || "").trim().replace(/\/+$/, "");
  if (url && !/^https?:\/\//i.test(url)) url = "http://" + url;
  return url;
}

async function call(route, body) {
  const url = baseUrl();
  if (!url) throw new Error("no server");
  const opt = { signal: AbortSignal.timeout(3000), headers: {} };
  if (server.token) opt.headers["X-Token"] = server.token;
  if (body) {
    opt.method = "POST";
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(url + route, opt);
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

async function poll(force) {
  if (busy) {
    if (force) again = true;
    return busy;
  }
  if ((!force && Date.now() - lastPoll < POLL_MS) || !contexts.size) return;
  lastPoll = Date.now();
  busy = (async () => {
    try {
      state = await call("/api/state");
      online = true;
    } catch {
      online = false;
    }
  })();
  await busy;
  busy = null;
  draw();
  if (again) {
    again = false;
    return poll(true);
  }
}

const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function wrap(value, width, maxLines) {
  const out = [];
  let line = "";
  for (let word of String(value || "").split(/\s+/).filter(Boolean)) {
    while (word.length > width) {
      if (line) { out.push(line); line = ""; }
      out.push(word.slice(0, width));
      word = word.slice(width);
    }
    if ((line + " " + word).trim().length > width) { out.push(line); line = word; } else { line = (line + " " + word).trim(); }
  }
  if (line) out.push(line);
  if (out.length > maxLines) { out.length = maxLines; out[maxLines - 1] = out[maxLines - 1].slice(0, width - 1) + "…"; }
  return out;
}

const label = (x, y, size, fill, content, weight = 600) =>
  `<text x="${x}" y="${y}" font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="middle">${esc(content)}</text>`;

function block(rows, y0, size, fill, step) {
  const longest = Math.max(1, ...rows.map((r) => r.length));
  const fit = Math.min(size, 240 / longest);
  return rows.map((r, i) => label(72, y0 + i * step, fit, fill, r, 600)).join("");
}

function frame(accent, body, active) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
<rect width="144" height="144" rx="18" fill="#15171c"/>
<rect x="3" y="3" width="138" height="138" rx="16" fill="none" stroke="${active ? accent : "#ffffff"}" stroke-opacity="${active ? 1 : 0.14}" stroke-width="${active ? 5 : 2}"/>
${body}</svg>`;
}

function shown() {
  const m = String((state && state.active_display_text) || "").match(/^(.*) \((#[0-9a-fA-F]{6})\)$/);
  return m ? { text: m[1], color: m[2] } : { text: "", color: "#777b86" };
}

const findPreset = (name) => ((state && state.settings.door_presets) || []).find((p) => p.label.toLowerCase() === String(name || "").toLowerCase());
const modeName = (code) => (Object.entries((state && state.anim_modes) || {}).find(([, c]) => c === code) || [code])[0];
const clock = (sec) => `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;

function render(kind, st) {
  if (!baseUrl()) return frame("#777b86", block(["Server", "eintragen"], 66, 20, "#a0a4ae", 26), false);
  if (!online || !state) return frame("#777b86", label(72, 66, 22, "#a0a4ae", "LED", 800) + label(72, 94, 16, "#a0a4ae", "OFFLINE"), false);
  const now = shown();
  const live = state.settings.live_activity.enabled;
  switch (kind) {
    case "display":
      return frame(now.color, `${label(72, 26, 14, live ? "#5fd68a" : "#a0a4ae", live ? "LIVE" : "MANUELL", 700)}<rect x="12" y="38" width="120" height="70" rx="8" fill="#000"/>${block(wrap(now.text || "-", 11, 3), 62, 17, now.color, 21)}${label(72, 132, 13, "#a0a4ae", state.connected ? "" : "Display getrennt", 500)}`, live);
    case "preset": {
      const p = findPreset(st.name);
      if (!p) return frame("#777b86", block(wrap(st.name ? `${st.name} fehlt` : "Preset wählen", 10, 3), 58, 18, "#a0a4ae", 22), false);
      const active = !live && now.text === String(p.text || "").toUpperCase();
      return frame(p.color, `<circle cx="72" cy="30" r="9" fill="${p.color}"/>${block(wrap(p.label, 10, 3), 72, 22, "#fff", 25)}`, active);
    }
    case "text": {
      const color = st.color || state.settings.appearance.color;
      const active = !live && now.text === String(st.text || "").toUpperCase();
      return frame(color, `${label(72, 26, 13, color, "TEXT", 700)}${block(wrap(st.text || "Text eingeben", 10, 3), 62, 20, "#fff", 24)}`, active);
    }
    case "animation": {
      const target = st.mode || "";
      const current = state.settings.appearance.anim_mode;
      return frame("#9b8cff", `${label(72, 26, 13, "#9b8cff", "ANIMATION", 700)}${block(wrap(modeName(target || current), 11, 3), 64, 19, "#fff", 23)}${label(72, 134, 12, "#a0a4ae", target ? "" : "nächste", 500)}`, !!target && target === current);
    }
    case "brightness": {
      const step = Number(st.step || 10);
      return frame("#ffd23d", `${label(72, 66, 54, "#ffd23d", step < 0 ? "−" : "+", 800)}${label(72, 104, 22, "#fff", `${state.settings.display.brightness}%`, 700)}${label(72, 130, 12, "#a0a4ae", "HELLIGKEIT", 600)}`, false);
    }
    case "timer": {
      const left = Number(state.countdown || 0);
      if (left > 0) return frame("#ff8a3d", `${label(72, 30, 13, "#ff8a3d", "TIMER", 700)}${label(72, 80, 34, "#fff", clock(left), 800)}${label(72, 120, 15, "#ff6b6b", "STOPP", 700)}`, blink);
      return frame("#ff8a3d", `${label(72, 30, 13, "#ff8a3d", "TIMER", 700)}${label(72, 84, 42, "#fff", String(Number(st.minutes || 15)), 800)}${label(72, 114, 16, "#fff", "MIN", 700)}`, false);
    }
    case "power": {
      const on = state.powered !== false;
      const color = on ? "#5fd68a" : "#ff6b6b";
      return frame(color, `<path d="M52 46 a30 30 0 1 0 40 0" fill="none" stroke="${color}" stroke-width="9" stroke-linecap="round"/><path d="M72 32 v36" stroke="${color}" stroke-width="9" stroke-linecap="round"/>${label(72, 130, 17, "#fff", on ? "AN" : "AUS", 700)}`, false);
    }
    default:
      return frame("#777b86", "", false);
  }
}

function draw() {
  for (const [context, ctx] of contexts) {
    const svg = render(ctx.kind, ctx.settings);
    if (svg === ctx.sig) continue;
    ctx.sig = svg;
    send({ event: "setImage", context, payload: { image: "data:image/svg+xml;charset=utf8," + encodeURIComponent(svg), target: 0 } });
  }
}

async function press(context, ctx) {
  const st = ctx.settings;
  try {
    if (!state) throw new Error("offline");
    switch (ctx.kind) {
      case "display": await call("/live/toggle"); break;
      case "preset":
        if (!findPreset(st.name)) throw new Error("preset");
        await call(`/preset/${encodeURIComponent(st.name)}`);
        break;
      case "text":
        if (!st.text) throw new Error("text");
        await call("/api/action", { action: "set_text", text: st.text, color: st.color || "" });
        break;
      case "animation": {
        const modes = Object.values(state.anim_modes);
        const next = st.mode || modes[(modes.indexOf(state.settings.appearance.anim_mode) + 1) % modes.length];
        await call("/api/action", { action: "set_appearance", anim_mode: next, icon: state.settings.appearance.icon });
        break;
      }
      case "brightness": {
        const value = Math.max(5, Math.min(100, state.settings.display.brightness + Number(st.step || 10)));
        await call(`/brightness/${value}`);
        break;
      }
      case "timer": await call(Number(state.countdown) > 0 ? "/stop" : `/timer/${Math.max(1, Number(st.minutes || 15))}`); break;
      case "power": await call(`/power/${state.powered === false ? "on" : "off"}`); break;
      default: return;
    }
    send({ event: "showOk", context });
  } catch {
    send({ event: "showAlert", context });
  }
  poll(true);
}

setInterval(() => {
  blink = !blink;
  poll(false);
  if (state && state.countdown > 0) draw();
}, 600);
