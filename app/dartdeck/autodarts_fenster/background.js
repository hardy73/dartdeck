chrome.runtime.onMessage.addListener((message) => {
  if (message === "close") chrome.windows.getAll().then((all) => all.forEach((w) => chrome.windows.remove(w.id)));
});
