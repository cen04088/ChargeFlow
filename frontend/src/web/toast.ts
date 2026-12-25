const SHOW_MS = 3000;
let el: HTMLElement | null = null;
let timer = 0;

/** 화면 아래에 잠깐 뜨는 안내. 열린 시트 위에도 보이도록 popover로 띄운다 */
export function showToast(message: string) {
  if (!el) {
    el = document.createElement("div");
    el.className = "w-toast";
    el.setAttribute("role", "status");
    el.setAttribute("popover", "manual");
    document.body.appendChild(el);
  }
  const node = el;
  node.textContent = message;
  if (typeof node.showPopover === "function") {
    if (node.matches(":popover-open")) node.hidePopover();
    node.showPopover();
  } else {
    node.classList.add("w-toast--on");
  }
  clearTimeout(timer);
  timer = window.setTimeout(() => {
    if (typeof node.hidePopover === "function") node.hidePopover();
    else node.classList.remove("w-toast--on");
  }, SHOW_MS);
}
