// Menue am rechten Rand zum Herausziehen oder Antippen, gleich wie "Menue" in fenster.qml. Mit Fernsteuerung der
// Wurferkennung, wenn sie auf diesem Rechner laeuft.
(() => {
  const DE = chrome.i18n.getUILanguage().startsWith("de");
  const T = DE ? {
    menu: "Menü", volume: "Lautstärke", reset: "Reset", calibrate: "Kalibrieren", sure: "Pfeile raus? Los", start: "Starten",
    window: "Fenster", full: "Vollbild", quit: "Beenden", ready: "Board bereit", takeout: "Pfeile ziehen",
    starting: "Board startet", stopped: "Board angehalten", gone: "Board antwortet nicht", busy: "Kalibriert …", done: "Kalibriert", again: "Zurückgesetzt", failed: "Hat nicht geklappt", wait: "Moment …",
    pair: "Board koppeln: bei dartcade anmelden, „Settings → Boards“ öffnen und diesen Code eingeben:", close: "Schließen",
  } : {
    menu: "Menu", volume: "Volume", reset: "Reset", calibrate: "Calibrate", sure: "Darts out? Go", start: "Start",
    window: "Window", full: "Full screen", quit: "Quit", ready: "Board ready", takeout: "Remove darts",
    starting: "Board starting", stopped: "Board stopped", gone: "Board not responding", busy: "Calibrating …", done: "Calibrated", again: "Reset done", failed: "That did not work", wait: "One moment …",
    pair: "Pair your board: sign in to dartcade, open “Settings → Boards” and enter this code:", close: "Close",
  };
  const WIDTH = 236;                   // wie in fenster.qml
  const ICONS = {                      // Linien in 26 x 26
    grip: "M16 5l-8 8 8 8", reset: "M21 13a8 8 0 1 1-2.6-5.9M19 2v6h-6", calibrate: "M13 2v6M13 18v6M2 13h6M18 13h6M13 13h.01",
    start: "M8 5l12 8-12 8z", smaller: "M9 2v7H2M17 24v-7h7", sound: "M3 10h4l6-5v16l-6-5H3zM17.5 9.5a5 5 0 0 1 0 7M20.5 6a10 10 0 0 1 0 14", larger: "M3 11V3h8M23 15v8h-8", quit: "M6 6l14 14M20 6L6 20",
  };
  const SVG = "http://www.w3.org/2000/svg";
  const full = matchMedia("(display-mode: fullscreen)");
  const host = document.createElement("div");
  host.id = "dartdeck-menue";
  host.style.cssText = "all:initial;position:fixed;right:0;top:50%;transform:translateY(-50%);z-index:2147483647";
  const hosts = [host];
  const root = host.attachShadow({ mode: "closed" });
  const css = new CSSStyleSheet();     // <style> koennte die Seite verbieten
  css.replaceSync(`
    #slide { display:flex; align-items:center; transition:transform .2s ease-out; font:600 18px sans-serif; color:#e8edf3;
             user-select:none; -webkit-user-select:none }
    #slide.drag { transition:none }
    button { all:unset; box-sizing:border-box; cursor:pointer; display:flex; align-items:center }
    button:focus-visible { outline:2px solid #4cc38a; outline-offset:-2px }
    svg { width:26px; height:26px; flex:none; fill:none; stroke:#e8edf3; stroke-width:3; stroke-linecap:round; stroke-linejoin:round }
    #grip { width:36px; height:72px; justify-content:center; background:#263140; opacity:.55; border-radius:16px 0 0 16px;
            box-shadow:0 0 12px #0008; touch-action:none }
    #slide { --o:100% }
    .open #grip { opacity:1; background:color-mix(in srgb, #263140 var(--o), transparent) }
    #grip.lit { background:var(--tone) }
    .open #grip.lit { background:color-mix(in srgb, var(--tone) var(--o), transparent) }
    #grip.lit.dark svg { stroke:#141922 }
    #grip.blink { animation:blink 1s infinite }
    @keyframes blink { 0%, 49.9% { background:var(--tone) } 50%, 100% { background:#263140 } }
    .open #grip.blink { animation-name:blink-open }
    @keyframes blink-open { 0%, 49.9% { background:color-mix(in srgb, var(--tone) var(--o), transparent) }
                            50%, 100% { background:color-mix(in srgb, #263140 var(--o), transparent) } }
    .veil { text-shadow:0 1px 3px #000 }
    .open #grip svg { transform:scaleX(-1) }
    #panel { box-sizing:border-box; width:${WIDTH}px; padding:12px; display:flex; flex-direction:column; gap:10px;
             background:color-mix(in srgb, #141922 var(--o), transparent); border-radius:18px 0 0 18px; box-shadow:0 0 12px #0008 }
    #panel button { height:60px; padding:0 16px; gap:14px; background:color-mix(in srgb, #263140 var(--o), transparent); border-radius:12px; touch-action:manipulation }
    #panel #inside button { padding:0 12px; gap:8px }
    #panel button:active { background:color-mix(in srgb, #364252 var(--o), transparent) }
    #panel #quit { background:color-mix(in srgb, #a33a40 var(--o), transparent) }
    #panel #calibrate.sure { background:color-mix(in srgb, #8a5a10 var(--o), transparent) }
    #panel button[disabled] { opacity:.45; pointer-events:none }
    #volume { box-sizing:border-box; position:relative; height:60px; padding:0 16px; display:flex; align-items:center; gap:14px;
              overflow:hidden; background:color-mix(in srgb, #263140 var(--o), transparent); border-radius:12px; cursor:pointer; touch-action:none }
    #volume[hidden], #mode[hidden] { display:none }
    #volume:focus-visible { outline:2px solid #4cc38a; outline-offset:-2px }
    #level { position:absolute; inset:0 auto 0 0; background:color-mix(in srgb, #2c7a57 var(--o), transparent) }
    #volume svg, #percent { position:relative }
    #board { --frame:#56677b; display:flex; flex-direction:column }      /* Rahmen in der Farbe der Lasche */
    #title { display:flex; gap:7px; height:24px; font-size:16px; line-height:22px }
    #title.lit { color:color-mix(in srgb, var(--frame) 70%, white) }
    #title::before, #title::after { content:""; flex:1; box-sizing:border-box; height:14px; margin-top:10px;
                                    border:0 solid var(--frame); border-top-width:2px }
    #title::before { border-left-width:2px; border-top-left-radius:14px }
    #title::after { border-right-width:2px; border-top-right-radius:14px }
    #inside { display:flex; flex-direction:column; gap:8px; padding:0 8px 8px; border:2px solid var(--frame); border-top:0;
              border-radius:0 0 14px 14px }
    #board[hidden] { display:none }
    #state { font-size:16px; font-weight:400; line-height:22px; height:22px; text-align:center; white-space:nowrap }
    #pair { position:fixed; left:50%; top:16px; transform:translateX(-50%); box-sizing:border-box; width:max-content; max-width:calc(100vw - 32px);
            display:flex; align-items:center; gap:16px; padding:10px 10px 10px 20px; font:400 17px/1.35 sans-serif; color:#e8edf3;
            background:#141922; border:2px solid #4cc38a; border-radius:14px; box-shadow:0 4px 24px #000a }
    #pair[hidden] { display:none }
    #code { font:700 28px monospace; letter-spacing:1px; white-space:nowrap; user-select:text; -webkit-user-select:text }
    #hide { flex:none; width:52px; height:52px; justify-content:center; background:#263140; border-radius:10px }`);
  root.adoptedStyleSheets = [css];

  const add = (parent, tag, id) => {
    const e = document.createElement(tag);
    e.id = id;
    parent.append(e);
    return e;
  };
  const draw = (e, icon, text) => {
    const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
    svg.setAttribute("viewBox", "0 0 26 26");
    path.setAttribute("d", ICONS[icon]);
    svg.append(path);
    e.replaceChildren(svg, text);
  };
  const slide = add(root, "div", "slide"), grip = add(slide, "button", "grip"), panel = add(slide, "div", "panel");
  const board = add(panel, "div", "board"), title = add(board, "div", "title"),
    inside = add(board, "div", "inside"), state = add(inside, "div", "state");
  title.textContent = "Autodarts";
  const button = (parent, id, click) => {
    const b = add(parent, "button", id);
    b.addEventListener("click", (e) => { e.stopPropagation(); stay(); click(); });
    return b;
  };
  draw(grip, "grip", "");
  grip.setAttribute("aria-label", T.menu);
  board.hidden = true;

  // ------------------------------------------------------------ Auf und zu
  let open = false, opened = 0, idle, poll;
  const show = (on) => {
    open = on;
    slide.classList.toggle("open", on);
    slide.style.transform = `translateX(${on ? 0 : WIDTH}px)`;
    panel.inert = !on;
    grip.setAttribute("aria-expanded", on);
    clearInterval(poll);
    ask(false);
    if (!on) return clearTimeout(idle);
    opened = Date.now();
    stay();
    look();
    lookVolume();
    lookSolid();
    poll = setInterval(() => { look(); lookVolume(); }, 1500);
  };
  const stay = () => {                 // schliesst sich von selbst, aber nicht waehrend etwas laeuft
    clearTimeout(idle);
    idle = setTimeout(() => (busy ? stay() : show(false)), 10000);
  };
  let from = null, moved = false;
  grip.addEventListener("pointerdown", (e) => { from = e.clientX; moved = false; grip.setPointerCapture(e.pointerId); });
  grip.addEventListener("pointermove", (e) => {
    if (from === null) return;
    const way = e.clientX - from;
    if (Math.abs(way) > 8) moved = true;
    if (!moved) return;
    slide.classList.add("drag");
    slide.style.transform = `translateX(${Math.min(WIDTH, Math.max(0, (open ? 0 : WIDTH) + way))}px)`;
  });
  const release = (e) => {
    if (from === null) return;
    const way = e.clientX - from;
    from = null;
    slide.classList.remove("drag");
    if (moved) show(open ? way < 40 : way < -40);
  };
  grip.addEventListener("pointerup", release);
  grip.addEventListener("pointercancel", release);
  grip.addEventListener("click", (e) => { e.stopPropagation(); if (!moved) show(!open); moved = false; });
  document.addEventListener("pointerdown", (e) => { if (open && !busy && !e.composedPath().includes(host)) show(false); }, true);

  // ------------------------------------------------------------ Lasche in der Farbe des Zustands
  const toneOf = () => {               // [Farbe, blinkt] wie in fenster.qml; leer = bereit
    const heard = globalThis.dartdeckState;        // {state, installed} von brett.js, nur auf den Seiten von Autodarts
    if (!heard) return [""];
    const s = heard.state;
    if (!s) return [heard.installed ? "#e5484d" : ""];         // ohne Wurferkennung bleibt sie grau
    if (calibrating || /^calib/i.test(s.status)) return ["#a070f0", true];
    if (/^(starting|stopping)/i.test(s.status)) return ["#2a6cf0", true];
    if (/^(offline|error)/i.test(s.status)) return ["#e5484d"];
    if (!s.running || /^stopped/i.test(s.status)) return ["#f07a1a"];
    return [/takeout/i.test(s.status) ? "#ffc21a" : ""];
  };
  const paintTone = () => {
    const [color, blink] = toneOf();
    grip.style.setProperty("--tone", color || "#263140");
    board.style.setProperty("--frame", color || "#56677b");
    title.classList.toggle("lit", !!color);
    grip.classList.toggle("lit", !!color);
    grip.classList.toggle("dark", color.startsWith("#f"));     // Pfeil auf Gelb und Orange dunkel
    grip.classList.toggle("blink", !!blink);
  };
  let calibrating = false;
  addEventListener("dartdeck-board", paintTone);
  paintTone();

  // ------------------------------------------------------------ Wurferkennung
  let busy = false, message = "", messageTimer, sureTimer;
  const send = (what) => chrome.runtime.sendMessage({ board: what }).catch(() => null);
  const say = (text, time = 3000) => {
    message = state.textContent = text;
    clearTimeout(messageTimer);
    if (time) messageTimer = setTimeout(() => { message = ""; look(); }, time);
  };
  const paint = (s) => {
    // ohne Wurferkennung ohne diesen Teil; ein offenes Menue behaelt seine Form, sonst rutscht "Beenden" unter den Finger
    if (!open || Date.now() - opened < 700) board.hidden = !s;
    if (!s) {
      reset.disabled = calibrate.disabled = true;
      if (!message) state.textContent = T.gone;
      return;
    }
    draw(reset, s.running ? "reset" : "start", s.running ? T.reset : T.start);
    reset.dataset.do = s.running ? "reset" : "start";
    calibrate.disabled = busy || !s.running;
    reset.disabled = busy;
    if (!message) state.textContent = /^starting/i.test(s.status) ? T.starting : !s.running ? T.stopped : /takeout/i.test(s.status) ? T.takeout : T.ready;
  };
  const look = async () => { const answer = await send("state"); if (!busy) paint(answer && answer.state); };
  const work = async (what, text) => {
    busy = true;
    calibrating = what === "calibrate";
    paintTone();
    reset.disabled = calibrate.disabled = true;
    say(text, 0);
    let answer = await send(what);
    if (what === "calibrate") {        // die Antwort kommt sofort, das Ergebnis erst spaeter
      for (let i = 0; answer && answer.ok && !/calib/i.test(answer.state.event) && i < 40; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        answer = await send("state");
      }
    }
    busy = calibrating = false;
    paintTone();
    const ok = answer && answer.ok && !/fail/i.test(answer.state.event);
    say(ok ? ({ calibrate: T.done, reset: T.again }[what] || T.ready) : T.failed);
    paint(answer && answer.state);
    if (open) stay();
  };
  const reset = button(inside, "reset", () => work(reset.dataset.do, T.wait));
  const ask = (on) => {                // mit Pfeilen im Board geht die Kalibrierung schief, darum einmal nachfragen
    clearTimeout(sureTimer);
    calibrate.classList.toggle("sure", on);
    draw(calibrate, "calibrate", on ? T.sure : T.calibrate);
    if (on) sureTimer = setTimeout(ask, 4000, false);
  };
  const calibrate = button(inside, "calibrate", () => {
    if (!calibrate.classList.contains("sure")) return ask(true);
    ask(false);
    work("calibrate", T.busy);
  });

  // ------------------------------------------------------------ Deckkraft, eingestellt in DartDeck
  const lookSolid = async () => {
    const answer = await chrome.runtime.sendMessage({ menu: true }).catch(() => null);
    if (!answer || !Number.isInteger(answer.solid)) return;
    mode.hidden = answer.pub === true;           // Kneipenmodus: kein Weg aus dem Vollbild heraus
    slide.style.setProperty("--o", `${answer.solid}%`);
    panel.classList.toggle("veil", answer.solid < 100);
  };

  // ------------------------------------------------------------ Lautstaerke des Systems
  const volume = add(panel, "div", "volume"), level = document.createElement("div"), percent = document.createElement("span");
  draw(volume, "sound", "");
  level.id = "level";
  percent.id = "percent";
  volume.prepend(level);
  volume.append(percent);
  volume.hidden = true;
  volume.tabIndex = 0;
  volume.setAttribute("role", "slider");
  volume.setAttribute("aria-label", T.volume);
  let loud = 0, held = false, wanted = null, sending = false;
  const paintVolume = (value) => {
    loud = value;
    level.style.width = `${value}%`;
    percent.textContent = `${value} %`;
    volume.setAttribute("aria-valuenow", value);
  };
  const lookVolume = async () => {
    if (held || sending) return;
    const answer = await chrome.runtime.sendMessage({ volume: null }).catch(() => null);
    const known = !!answer && Number.isInteger(answer.volume);
    if (!open || Date.now() - opened < 700) volume.hidden = !known;
    if (known && !held && !sending) paintVolume(answer.volume);
  };
  const setVolume = async (value) => { // immer nur eine Anfrage unterwegs, danach die neueste Stellung
    value = Math.min(100, Math.max(0, Math.round(value)));
    if (value === loud) return;
    paintVolume(value);
    stay();
    wanted = value;
    if (sending) return;
    sending = true;
    while (wanted !== null) {
      const next = wanted;
      wanted = null;
      await chrome.runtime.sendMessage({ volume: next }).catch(() => null);
    }
    sending = false;
  };
  const slideVolume = (e) => {
    const box = volume.getBoundingClientRect();
    setVolume((e.clientX - box.left - 12) / (box.width - 24) * 100);
  };
  volume.addEventListener("pointerdown", (e) => { held = true; volume.setPointerCapture(e.pointerId); stay(); slideVolume(e); });
  volume.addEventListener("pointermove", (e) => { if (held) slideVolume(e); });
  for (const end of ["pointerup", "pointercancel"]) volume.addEventListener(end, () => { held = false; });
  volume.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5 }[e.key];
    if (step) { e.preventDefault(); e.stopPropagation(); setVolume(loud + step); }
  });

  // ------------------------------------------------------------ dartcade: Kopplungscode, bis das Board gekoppelt ist
  if (location.hostname === "play.dartca.de") {
    const pairHost = document.createElement("div");      // eigener Halter: "fixed" gilt in host nicht fuer das Fenster
    pairHost.style.cssText = "all:initial;position:fixed;z-index:2147483646";
    const pairRoot = pairHost.attachShadow({ mode: "closed" });
    pairRoot.adoptedStyleSheets = [css];
    hosts.push(pairHost);
    const pair = add(pairRoot, "div", "pair"), text = add(pair, "span", "pairtext"), code = add(pair, "b", "code");
    text.textContent = T.pair;
    pair.hidden = true;
    let away = false;
    const hide = add(pair, "button", "hide");
    draw(hide, "quit", "");
    hide.setAttribute("aria-label", T.close);
    hide.addEventListener("click", (e) => { e.stopPropagation(); away = pair.hidden = true; });
    const lookPair = async () => {
      if (away) return;
      const answer = await chrome.runtime.sendMessage({ pairing: true }).catch(() => null);
      if (away) return;
      code.textContent = (answer && answer.code) || "";
      pair.hidden = !code.textContent;
    };
    lookPair();
    setInterval(lookPair, 4000);
  }

  // ------------------------------------------------------------ Fenster
  const mode = button(panel, "mode", () => { chrome.runtime.sendMessage("toggle"); show(false); });
  const drawMode = () => draw(mode, full.matches ? "smaller" : "larger", full.matches ? T.window : T.full);
  drawMode();
  full.addEventListener("change", drawMode);
  draw(button(panel, "quit", () => chrome.runtime.sendMessage("close")), "quit", T.quit);
  draw(reset, "reset", T.reset);
  show(false);
  look();
  lookSolid();
  lookVolume();                        // jetzt schon, sonst rutschen die Knoepfe beim ersten Oeffnen
  const attach = () => { for (const h of hosts) if (!h.isConnected) document.documentElement.append(h); };
  attach();
  new MutationObserver(attach).observe(document.documentElement, { childList: true });
})();
