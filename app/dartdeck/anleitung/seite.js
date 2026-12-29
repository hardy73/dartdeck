// Kapitel umschalten, Suche, Vor und Zurueck
const all = [...document.querySelectorAll("section")], list = document.querySelector("nav div"), q = document.querySelector("#q");
const name = (s) => s.querySelector("h1").textContent;
function link(s, target, hint) {
  const a = document.createElement("a");
  a.href = "#" + target;
  a.textContent = name(s);
  if (hint) a.append(Object.assign(document.createElement("mark"), { textContent: hint }));
  return a;
}
function menu() {
  const now = document.querySelector("section.on"), words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
  list.replaceChildren();
  for (const s of all) {
    if (!words.length) {
      const a = link(s, s.id);
      if (s === now) a.setAttribute("aria-current", "page");
      list.append(a);
      continue;
    }
    const parts = [...s.querySelectorAll("h1, h2, p, li, td, summary")];
    const hits = parts.filter((e) => words.every((w) => e.textContent.toLowerCase().includes(w))).slice(0, 3);
    for (const e of hits) {
      e.id ||= s.id + "-" + parts.indexOf(e);
      list.append(link(s, e.id, e.tagName === "H1" ? "" : e.textContent.slice(0, 90)));
    }
  }
  if (!list.children.length) list.append(Object.assign(document.createElement("p"), { textContent: q.dataset.none }));
}
function show() {
  const goal = document.getElementById(decodeURIComponent(location.hash.slice(1))) || all[0], s = goal.closest("section");
  all.forEach((x) => x.classList.toggle("on", x === s));
  goal.closest("details")?.setAttribute("open", "");
  menu();
  if (goal === s) scrollTo(0, 0);
  else goal.scrollIntoView({ block: "center" });
}
all.forEach((s, i) => {
  const go = document.createElement("div");
  go.className = "go";
  if (i) go.append(Object.assign(link(all[i - 1], all[i - 1].id), { textContent: "← " + name(all[i - 1]) }));
  if (all[i + 1]) go.append(Object.assign(link(all[i + 1], all[i + 1].id), { textContent: name(all[i + 1]) + " →" }));
  s.append(go);
});
q.addEventListener("input", menu);
addEventListener("hashchange", show);
show();
