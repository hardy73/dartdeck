// Lasche am rechten Rand: erster Tipp zeigt "Beenden", erst der zweite schliesst (nicht aus Versehen im Spiel).
(() => {
  const WORDS = { de: ["Beenden", "Autodarts beenden"] }[navigator.language.slice(0, 2)] || ["Quit", "Quit Autodarts"];
  const host = document.createElement("div");
  host.id = "dartdeck-beenden";
  host.style.cssText = "all:initial;position:fixed;right:0;top:50%;transform:translateY(-50%);z-index:2147483647";
  const root = host.attachShadow({ mode: "closed" });
  const button = document.createElement("button");
  button.style.cssText = "border:0;margin:0;cursor:pointer;touch-action:manipulation;height:72px;color:#e8edf3;" +
    "font:600 20px sans-serif;border-radius:16px 0 0 16px;box-shadow:0 0 12px #0008";
  let timer;
  const closed = () => {
    button.textContent = "✕";
    button.setAttribute("aria-label", WORDS[1]);
    Object.assign(button.style, { width: "36px", padding: "0", background: "#263140", opacity: ".55" });
  };
  button.addEventListener("click", (e) => {
    e.stopPropagation();
    if (button.textContent !== "✕") return chrome.runtime.sendMessage("close");
    button.textContent = WORDS[0];
    Object.assign(button.style, { width: "auto", padding: "0 28px", background: "#a33a40", opacity: "1" });
    clearTimeout(timer);
    timer = setTimeout(closed, 4000);
  });
  closed();
  root.append(button);
  const attach = () => { if (!host.isConnected) document.documentElement.append(host); };
  attach();
  new MutationObserver(attach).observe(document.documentElement, { childList: true });
})();
