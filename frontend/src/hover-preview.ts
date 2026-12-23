let active: HTMLAnchorElement | null = null;
let timer = 0;
let opened = false;
const observer = new MutationObserver(() => {
  if (!active?.isConnected) dismiss();
});

function dismiss(allowTransfer = false): void {
  clearTimeout(timer);
  observer.disconnect();
  active = null;
  if (opened && typeof pycmd === "function") {
    pycmd(allowTransfer ? "AnkiNoteLinker-hoverLeave" : "AnkiNoteLinker-hoverClose");
  }
  opened = false;
}

document.addEventListener("mouseover", (event) => {
  if (!(event.target instanceof Element) || event.buttons !== 0) return;
  const link = event.target.closest<HTMLAnchorElement>("a.noteLink[data-anl-nid]");
  if (!link || link === active) return;
  dismiss();
  active = link;
  observer.observe(document.body, { childList: true, subtree: true });
  timer = window.setTimeout(() => {
    if (typeof pycmd !== "function" || !link.isConnected) return;
    opened = true;
    pycmd("AnkiNoteLinker-hoverPreview" + (link.dataset.anlNid ?? ""));
  }, 400);
});

document.addEventListener("mouseout", (event) => {
  if (!active || !(event.target instanceof Node) || !active.contains(event.target)) return;
  if (event.relatedTarget instanceof Node && active.contains(event.relatedTarget)) return;
  dismiss(true);
});
document.addEventListener("mousedown", () => dismiss(), true);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") dismiss();
});
window.addEventListener("scroll", () => dismiss(), true);
window.addEventListener("pagehide", () => dismiss());
