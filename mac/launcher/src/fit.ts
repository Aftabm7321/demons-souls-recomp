// The cards' lists read in full: one whose chosen value is wider than its box gets the width it
// needs, on a line of its own under the name when the two do not fit side by side (.opt.long).
let ctx: CanvasRenderingContext2D | null | undefined;
let queued = false;

function fit() {
  queued = false;
  ctx ??= document.createElement("canvas").getContext("2d");
  if (!ctx) return;
  for (const sel of document.querySelectorAll<HTMLSelectElement>(".set-card div.opt > select")) {
    const row = sel.parentElement!;
    row.classList.remove("long");
    sel.style.minWidth = "";
    const box = sel.getBoundingClientRect().width;
    const text = sel.selectedOptions[0]?.textContent ?? "";
    if (!box || !text) continue;
    const s = getComputedStyle(sel);
    ctx.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    // padding and border, and a few pixels the platform's own list takes
    const need = Math.ceil(ctx.measureText(text).width + parseFloat(s.paddingLeft) + parseFloat(s.paddingRight)) + 8;
    if (need <= box) continue;
    row.classList.add("long");
    sel.style.minWidth = `${need}px`;
  }
}

export function scheduleFit() {
  if (queued || typeof requestAnimationFrame !== "function") return;
  queued = true;
  requestAnimationFrame(fit);
}

/** Again when a card changes size (the window, a row shown or hidden, the Play page coming back). */
export function watchFit() {
  if (typeof ResizeObserver !== "function") return;
  const seen = new ResizeObserver(scheduleFit);
  document.querySelectorAll(".set-card").forEach((c) => seen.observe(c));
  scheduleFit();
}
