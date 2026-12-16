// The setup screens' pieces as DOM builders: state in, elements out. No Tauri here, so each one is
// tested in happy-dom (view.test.ts) with the fixtures' states.
import { ErrorInfo, CleanupInfo, RunState, StepRow, etaMinutes, fraction, hex, stepFraction } from "./model";
import { SKey, has, size, st, stepTitle } from "./strings";

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text) e.textContent = text;
  return e;
}

export function button(text: string, cls = "", onClick?: () => void): HTMLButtonElement {
  const b = el("button", cls, text);
  b.type = "button";
  if (onClick) b.addEventListener("click", onClick);
  return b;
}

const ICON: Record<StepRow["state"], string> = { todo: "○", running: "◐", done: "✓", skip: "✓", fail: "✕" };

export function clock(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  return h ? `${h}:${String(m % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`;
}

/** One step row: icon, name, time, its own bar and the download / build plan line. */
export function stepRow(r: StepRow, run: RunState, now: number): HTMLLIElement {
  const li = el("li", `setup-step state-${r.state}`);
  li.dataset.step = r.id;
  const head = el("div", "row setup-step-head");
  head.append(el("span", "setup-step-icon", ICON[r.state]), el("span", "grow setup-step-name", stepTitle(r.id, r.title)));
  if (r.started !== undefined) head.append(el("span", "small muted setup-step-time", clock((r.ended ?? now) - r.started)));
  li.append(head);
  if (r.state === "running" && (r.download || r.total)) {
    const bar = el("div", "progress setup-sub");
    const fill = el("div");
    fill.style.width = `${(stepFraction(r) * 100).toFixed(1)}%`;
    bar.append(fill);
    li.append(bar);
  }
  if (r.state === "running" && r.download) {
    const d = r.download;
    li.append(el("div", "small muted setup-dl", `${d.name}: ${st("setup.downloading", { done: size(d.done), total: size(d.total), rate: d.rate ? size(d.rate) : "…" })} · ${d.host}`));
  } else if (r.state === "running" && r.total) {
    li.append(el("div", "small muted", `${r.done ?? 0} / ${r.total}${r.unit ? " " + r.unit : ""}`));
  }
  if ((r.id === "build" || r.id === "plan") && run.buildplan && r.state !== "todo") {
    const b = run.buildplan;
    const text = b.compiles !== null && b.minutes !== null && b.jobs !== null ? st("setup.buildplan", { n: b.compiles, min: b.minutes, jobs: b.jobs }) : b.text;
    li.append(el("div", "small setup-buildplan", text));
  }
  if (r.state === "skip" && r.why && r.why !== "done") li.append(el("div", "small muted", r.why));
  return li;
}

export function stepsList(run: RunState, now: number): HTMLUListElement {
  const ul = el("ul", "setup-steps");
  for (const r of run.steps) ul.append(stepRow(r, run, now));
  return ul;
}

/** The overall bar's width (0..100) and the ETA text. */
export function overall(run: RunState, now: number): { pct: number; eta: string } {
  const pct = Math.round(fraction(run) * 1000) / 10;
  const m = etaMinutes(run, now);
  const eta = m === null ? "" : m < 1 ? st("setup.etaSoon") : st("setup.eta", { min: Math.ceil(m) });
  return { pct, eta };
}

/** The error's headline and what to do, from its code (the backend's text is the fallback). */
export function errorWords(e: ErrorInfo): { title: string; todo: string } {
  const x = e.extra as Record<string, unknown>;
  const vars: Record<string, string | number | null | undefined> = {
    host: typeof x.host === "string" ? x.host : "?",
    free: typeof x.free === "number" ? size(x.free) : "?",
    need: typeof x.need === "number" ? size(x.need) : "?",
    drive: typeof x.drive === "string" ? x.drive : "",
    title_id: typeof x.title_id === "string" ? x.title_id : "?",
    serial: typeof x.serial === "string" ? x.serial : "",
    path: typeof x.path === "string" ? x.path : "",
    pid: typeof x.pid === "number" ? x.pid : "?",
    op: typeof x.op === "string" ? x.op : "",
    detail: typeof x.detail === "string" ? x.detail : e.text,
    command: typeof x.command === "string" ? x.command : "",
    exit: typeof x.exit === "number" ? hex(x.exit) : "?",
  };
  const k = `err.${e.code}`;
  if (!has(k)) return { title: e.text || e.code, todo: e.hint ?? "" };
  const doKey = `${k}.do`;
  let todo = has(doKey) ? st(doKey as SKey, vars) : e.hint ?? "";
  if (e.code === "crashed" && (x.why === "av" || x.why === "memory")) todo += " " + st(`err.crashed.${x.why}` as SKey);
  return { title: st(k as SKey, vars), todo };
}

export function errorPanel(e: ErrorInfo, failedTitle: string | null): HTMLElement {
  const box = el("div", "banner setup-error");
  box.dataset.code = e.code;
  const w = errorWords(e);
  box.append(el("strong", "setup-error-title", w.title));
  if (failedTitle) box.append(el("p", "small muted", failedTitle));
  if (w.todo) box.append(el("p", "setup-error-todo", w.todo));
  // the backend's own words, when they add something
  if (e.text && e.text !== w.title && e.text !== w.todo) box.append(el("p", "small muted setup-error-text", e.text));
  if (e.hint && e.hint !== w.todo && e.code !== "network") box.append(el("p", "small setup-error-hint", e.hint));
  return box;
}

const KIND_WORD: Record<string, string> = { compiler: "compiler", tools: "tools", lifted: "lifted code", build: "build", game: "game files" };

/** "Freed 3.4 GB: ...", "Kept: compiler 2.1 GB, ...", and every item in a table. */
export function cleanupSummary(c: CleanupInfo): HTMLElement {
  const box = el("div", "setup-cleanup");
  const gone = c.items.filter((i) => i.action === "deleted" || i.action === "would_delete");
  const kept = c.items.filter((i) => i.action === "kept");
  const whats = (list: typeof c.items) => Array.from(new Set(list.map((i) => i.why || i.path))).join(", ");
  if (c.freed > 0 || gone.length) box.append(el("p", "setup-freed", st("setup.freed", { size: size(c.freed), what: whats(gone) })));
  if (kept.length) {
    const byKind = new Map<string, number>();
    for (const i of kept) {
      const k = KIND_WORD[i.kind ?? ""] ?? i.why ?? i.path;
      byKind.set(k, (byKind.get(k) ?? 0) + i.bytes);
    }
    box.append(el("p", "small muted setup-kept", st("setup.kept", { what: [...byKind].map(([k, b]) => `${k} ${size(b)}`).join(", ") })));
  }
  if (c.items.length) {
    const det = el("details", "setup-cleanup-table");
    det.append(el("summary", "", st("setup.cleanupTable")));
    const table = el("table", "small");
    const tr = el("tr");
    for (const h of ["setup.col.path", "setup.col.size", "setup.col.action", "setup.col.why"] as SKey[]) tr.append(el("th", "", st(h)));
    table.append(tr);
    for (const i of c.items) {
      const row = el("tr", `act-${i.action}`);
      const act = `setup.act.${i.action}`;
      row.append(el("td", "path", i.path), el("td", "", size(i.bytes)), el("td", "", has(act) ? st(act) : i.action), el("td", "", i.why ?? ""));
      table.append(row);
    }
    det.append(table);
    box.append(det);
  }
  return box;
}

export interface FolderIssue {
  code: string;
  detail: string | null;
}
export interface FolderCheck {
  path: string;
  problems: FolderIssue[];
  warnings: FolderIssue[];
  free: number | null;
  need: number;
  exists: boolean;
  isKit: boolean;
}

/** The folder checks as inline lines (problems first). */
export function folderIssues(c: FolderCheck): HTMLElement {
  const box = el("div", "setup-folder-issues");
  const line = (i: FolderIssue, bad: boolean) => {
    const k = `folder.${i.code}`;
    const text = has(k) ? st(k as SKey, { detail: i.detail, free: size(c.free), need: size(c.need) }) : i.code;
    const p = el("p", `small ${bad ? "bad" : "warn-text"}`, text);
    p.dataset.code = i.code;
    return p;
  };
  for (const i of c.problems) box.append(line(i, true));
  for (const i of c.warnings) box.append(line(i, false));
  if (!c.problems.length && c.free !== null) box.append(el("p", "small muted", st("setup.free", { free: size(c.free) })));
  return box;
}

export interface DiscImage {
  kind: string;
  title_id: string;
  supported: boolean;
  region: string;
  serial: string;
  name: string;
  encrypted: boolean;
  key_found: string;
  update_104: boolean;
  redump_page?: string | null;
}

/** "Demon's Souls, Europe (BLES-00932)" or why not. */
export function discLine(img: DiscImage | null): { ok: boolean; text: string } {
  if (!img) return { ok: false, text: "" };
  if (!img.supported) return { ok: false, text: st("setup.discBad", { id: img.title_id || img.serial || "?" }) };
  return { ok: true, text: st("setup.discOk", { name: img.name, serial: img.serial }) };
}

/** A typed disc key: 32 hex digits (spaces and dashes are ignored). */
export function cleanKey(k: string): string | null {
  const v = k.replace(/[\s-]/g, "");
  return /^[0-9a-fA-F]{32}$/.test(v) ? v.toUpperCase() : null;
}

/** The time estimate on Ready: build.py's numbers are for 8 cores; fewer take longer. */
export function minutesRange(cores: number): [number, number] {
  const f = Math.max(0.6, Math.min(3, 8 / Math.max(1, cores)));
  return [Math.round(30 * f), Math.round(70 * f)];
}
