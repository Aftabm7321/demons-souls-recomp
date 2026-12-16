// Advanced > Install / rebuild: the result of a rebuild run through the old runner (macOS's
// rebuild.sh, Linux's build.sh, and a Windows kit without setup\run.py: BUILD.bat). A card at the
// top of the tab, so the page the player lands on (Updates' "Rebuild the game" opens it scrolled to
// the top) says what is going on and how it ended: rebuilt (and whether anything needed compiling),
// cancelled, failed (the last log lines, Copy log), or could not even start.
import { t } from "./i18n";

export type RebuildOutcome =
  | { kind: "running"; secs: number; pct: number | null }
  | { kind: "done"; secs: number; compiled: number | null }
  | { kind: "cancelled"; secs: number }
  | { kind: "failed"; secs: number; code: number; tail: string[] }
  | { kind: "startFailed"; error: string };

/** The build's size from its output: the largest N of setup/build.py's "compiling k/N (p%)"
 *  progress lines or ninja's own "[k/N]" lines; 0 for "ninja: no work to do"; null when the
 *  output says nothing about it. */
export function compileTotal(log: string[]): number | null {
  let n: number | null = null;
  for (const line of log) {
    if (/ninja: no work to do/.test(line)) n = Math.max(n ?? 0, 0);
    for (const m of line.matchAll(/(?:^|\s)\[?(\d+)\/(\d+)\]?\s+\(\d+%\)|^\s*\[(\d+)\/(\d+)\]\s/g)) {
      const total = Number(m[2] ?? m[4]);
      if (Number.isFinite(total)) n = Math.max(n ?? 0, total);
    }
  }
  return n;
}

/** How far the compile is, 0-1, from the last "k/N (p%)" or "[k/N]" line near the end; null before one. */
export function compileFraction(log: string[]): number | null {
  for (let i = log.length - 1; i >= Math.max(0, log.length - 200); i--) {
    const all = [...log[i].matchAll(/(?:^|\s)\[?(\d+)\/(\d+)\]?\s+\(\d+%\)|^\s*\[(\d+)\/(\d+)\]\s/g)];
    const m = all[all.length - 1];
    if (m) return Math.min(1, Number(m[1] ?? m[3]) / Math.max(1, Number(m[2] ?? m[4])));
  }
  return null;
}

/** "Nothing needed recompiling": no compile at all, or the one file and the link (ninja's 1/2);
 *  a quick success whose output names no count counts too. */
export function nothingCompiled(o: { secs: number; compiled: number | null }): boolean {
  return o.compiled === null ? o.secs < 60 : o.compiled <= 2;
}

/** The last lines worth showing: \r progress redraws folded to their last state, blank lines dropped. */
export function logTail(log: string[], n = 12): string[] {
  const out: string[] = [];
  for (const raw of log) {
    const parts = raw.split("\r").map((p) => p.trimEnd()).filter((p) => p.trim());
    if (parts.length) out.push(parts[parts.length - 1]);
  }
  return out.slice(-n);
}

/** How a finished run ended. */
export function outcomeOf(code: number, cancelled: boolean, secs: number, log: string[]): RebuildOutcome {
  if (cancelled) return { kind: "cancelled", secs };
  if (code === 0) return { kind: "done", secs, compiled: compileTotal(log) };
  return { kind: "failed", secs, code, tail: logTail(log) };
}

export function clock(secs: number): string {
  const s = Math.max(0, Math.round(secs));
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export interface ResultActions {
  cancel: () => void;
  copyLog: () => void;
  showLog: () => void;
  dismiss: () => void;
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

function btn(text: string, cls: string, run: () => void): HTMLButtonElement {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", run);
  return b;
}

function runningText(pct: number | null, secs: number): string {
  return pct === null ? t("rb.runningTextNoPct", { time: clock(secs) }) : t("rb.runningText", { pct, time: clock(secs) });
}

/** Fill the card (hidden while there is nothing to say). */
export function renderRebuildResult(box: HTMLElement, o: RebuildOutcome | null, a: ResultActions) {
  box.classList.toggle("hidden", !o);
  // a running card is updated in place (it is redrawn every second: Cancel must stay clickable)
  if (o?.kind === "running" && box.dataset.kind === "running" && box.querySelector(".rebuild-running-text")) {
    box.querySelector(".rebuild-running-text")!.textContent = runningText(o.pct, o.secs);
    box.querySelector<HTMLElement>(".progress > div")!.style.width = `${o.pct ?? 0}%`;
    return;
  }
  box.replaceChildren();
  box.dataset.kind = o?.kind ?? "";
  if (!o) return;
  const tone = o.kind === "done" ? "ok" : o.kind === "running" ? "running" : o.kind === "cancelled" ? "warn" : "bad";
  box.className = `card rebuild-result rebuild-${tone}`;
  const acts = el("div", "row actions");
  if (o.kind === "running") {
    box.append(el("h3", "card-title", t("rb.running")), el("p", "rebuild-running-text", runningText(o.pct, o.secs)));
    const bar = el("div", "progress");
    const fill = el("div");
    fill.style.width = `${o.pct ?? 0}%`;
    bar.append(fill);
    box.append(bar);
    acts.append(btn(t("install.cancel"), "danger", a.cancel), btn(t("rb.showLog"), "link", a.showLog));
  } else if (o.kind === "done") {
    box.append(el("h3", "card-title", t("rb.done")), el("p", "", t("rb.doneText", { time: clock(o.secs) })));
    box.append(el("p", "small rebuild-compiled", nothingCompiled(o) ? t("rb.nothing") : t("rb.compiled", { n: o.compiled ?? "?" })));
    acts.append(btn(t("rb.showLog"), "link", a.showLog), btn(t("rb.dismiss"), "link", a.dismiss));
  } else if (o.kind === "cancelled") {
    box.append(el("h3", "card-title", t("rb.cancelled")), el("p", "", t("rb.cancelledText", { time: clock(o.secs) })));
    acts.append(btn(t("rb.showLog"), "link", a.showLog), btn(t("rb.dismiss"), "link", a.dismiss));
  } else if (o.kind === "failed") {
    box.append(el("h3", "card-title", t("rb.failed")), el("p", "", t("rb.failedText", { code: o.code, time: clock(o.secs) })));
    box.append(el("pre", "log short rebuild-tail", o.tail.join("\n")));
    acts.append(btn(t("install.copyLog"), "rebuild-copy", a.copyLog), btn(t("rb.showLog"), "link", a.showLog), btn(t("rb.dismiss"), "link", a.dismiss));
  } else {
    box.append(el("h3", "card-title", t("rb.startFailed")), el("pre", "log short rebuild-tail", o.error));
    acts.append(btn(t("rb.dismiss"), "link", a.dismiss));
  }
  box.append(acts);
}
