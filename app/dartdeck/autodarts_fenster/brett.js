// Setzt das Dartboard und die Statusanzeige aus DartDeck in Autodarts ein. Die Regeln schreibt autodarts_brett.py, und
// das Programm aus browser.py schickt sie bei jeder Aenderung neu.
(() => {
  // Arcade Darts fragt DartBridge direkt; die Adresse steht in seinem Speicher. Eine fremde Adresse bleibt, wie sie ist.
  const mine = /^#dartdeck=(localhost:\d{2,5})$/.exec(location.hash);
  if (mine && location.hostname === "arcadedarts.vercel.app") {
    const KEY = "ArcadeDarts_ipAddress";
    if (/^(localhost(:\d+)?|127\..*)?$/.test(localStorage.getItem(KEY) || "")) localStorage.setItem(KEY, mine[1]);
    history.replaceState(history.state, "", location.pathname + location.search);
  }
  const autodarts = /(^|\.)autodarts\.(io|com)$/.test(location.hostname);      // sonst nur die Farbe der Lasche
  const BOARD = '[role="img"][aria-label="Dartboard"]';
  const sheet = new CSSStyleSheet(), known = new WeakSet();
  const size = new ResizeObserver((all) => {       // Ring und Glow wachsen mit dem Board
    for (const { target } of all) if (target.offsetWidth) target.style.setProperty("--dd", `${target.offsetWidth}px`);
  });
  let due = false;
  const look = () => {
    due = false;
    if (!document.adoptedStyleSheets.includes(sheet)) document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    for (const board of document.querySelectorAll(BOARD)) {
      if (known.has(board)) continue;
      known.add(board);
      size.observe(board);
    }
  };
  if (autodarts) new MutationObserver(() => { if (!due) { due = true; requestAnimationFrame(look); } })
    .observe(document, { childList: true, subtree: true });
  if (autodarts) look();
  const connect = () => {
    let port;
    try {
      port = chrome.runtime.connect({ name: "brett" });
    } catch { return; }                // Erweiterung wurde neu geladen
    port.onMessage.addListener((message) => {
      if (autodarts && typeof message.css === "string") sheet.replaceSync(message.css);
      if (message.board) {
        const state = message.board.state;
        // "Pfeile stecken noch" zeigt Autodarts selbst nicht an, darauf achten die Regeln
        document.documentElement.dataset.dartdeckBoard = state && /^takeout$/i.test(state.status) ? "takeout" : "";
        globalThis.dartdeckState = message.board;        // fuer content.js, das vielleicht erst noch startet
        dispatchEvent(new Event("dartdeck-board"));
      }
    });
    port.onDisconnect.addListener(() => setTimeout(connect, 5000));
  };
  connect();
})();
