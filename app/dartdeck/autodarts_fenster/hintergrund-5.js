// Nach jeder Aenderung umbenennen (auch in manifest.json): Chromium behaelt sonst die alte Fassung im Zwischenspeicher.
const tell = (message) => chrome.runtime.sendNativeMessage("de.dartdeck.fenster", message).catch(() => null);      // browser.py

chrome.runtime.onMessage.addListener((message, sender, answer) => {
  if (message === "close") chrome.windows.getAll().then((all) => all.forEach((w) => chrome.windows.remove(w.id)));
  if (message === "toggle") toggle(sender.tab.windowId);
  if (typeof message === "string") return false;
  tell(message).then(answer);          // Wurferkennung oder Lautstaerke
  return true;                         // Antwort kommt spaeter
});

async function toggle(id) {
  const { state, type } = await chrome.windows.get(id);
  const full = state !== "fullscreen";
  await chrome.windows.update(id, { state: full ? "fullscreen" : "normal" });
  if (type !== "normal") tell({ full });       // "normal" = mit Leiste, nur zum Einstellen der Erweiterungen
}

// Dartboard: ein Programm je Seite, das wartet und Aenderungen schickt
chrome.runtime.onConnect.addListener((page) => {
  const host = chrome.runtime.connectNative("de.dartdeck.fenster");
  host.onMessage.addListener((message) => page.postMessage(message));
  host.onDisconnect.addListener(() => { void chrome.runtime.lastError; page.disconnect(); });
  page.onDisconnect.addListener(() => host.disconnect());
  host.postMessage({ watch: true });
});

// Erweiterungen aus dem Chrome Web Store: DartDeck zeigt sie unter "Autodarts" und schaltet sie von dort ein und aus
async function installed() {
  const all = await chrome.management.getAll();
  return all.filter((e) => e.type === "extension" && e.installType === "normal").map((e) => ({ id: e.id, name: e.name, on: e.enabled }));
}

let work = Promise.resolve();
const report = () => (work = work.then(async () => {
  const answer = await tell({ extensions: await installed() });
  const wish = Object.entries(answer?.wish ?? {});
  if (wish.length) {
    for (const [id, on] of wish) await chrome.management.setEnabled(id, on).catch(() => {});      // schon entfernt
    await tell({ extensions: await installed(), done: true });
    for (const tab of await chrome.tabs.query({})) chrome.tabs.reload(tab.id).catch(() => {});    // gilt sofort
  }
  if (answer?.manage) chrome.tabs.create({ url: "chrome://extensions/" });
}).catch(() => {}));

for (const what of ["onInstalled", "onUninstalled", "onEnabled", "onDisabled"]) chrome.management[what].addListener(report);
report();
