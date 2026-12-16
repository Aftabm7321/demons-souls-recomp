// The setup / build / update run as the window sees it: a pure reducer over the backend's
// protocol v1 events (docs/LAUNCHER.md, gui_design.md 4.2), its text lines and its exit.
// Nothing here touches the DOM or Tauri, so every screen state can be tested with fake event
// streams (src/setup/fixtures).
//
// The one exception to "pure": the log is an append-only ring (20k lines) shared between states,
// so a busy build does not copy it on every line.

export type StepState = "todo" | "running" | "done" | "skip" | "fail";

export interface StepRow {
  id: string;
  title: string;
  weight: number;
  state: StepState;
  /** The launcher's own bootstrap (Python, Git): kept when the backend's plan arrives. */
  boot?: boolean;
  started?: number;
  ended?: number;
  done?: number;
  total?: number;
  unit?: string;
  download?: { name: string; host: string; done: number; total: number | null; rate: number | null };
  /** When the last download event came (for its rate). */
  dlAt?: number;
  why?: string;
}

export interface BuildPlan {
  compiles: number | null;
  minutes: number | null;
  jobs: number | null;
  big: boolean;
  text: string;
  compiler?: string;
}

export interface ErrorInfo {
  code: string;
  step: string | null;
  text: string;
  hint: string | null;
  /** The event's other fields (host, need, free, pid, ...). */
  extra: Record<string, unknown>;
}

export interface CleanupItem {
  path: string;
  bytes: number;
  action: string;
  kind?: string;
  why?: string;
}

export interface CleanupInfo {
  freed: number;
  items: CleanupItem[];
  deep: boolean;
  dryRun: boolean;
}

export type Phase = "idle" | "running" | "done" | "failed" | "cancelled" | "crashed";

export class LogRing {
  lines: string[] = [];
  dropped = 0;
  constructor(readonly max = 20000) {}
  push(l: string) {
    this.lines.push(l);
    if (this.lines.length > this.max + 1000) {
      const cut = this.lines.length - this.max;
      this.lines.splice(0, cut);
      this.dropped += cut;
    }
  }
  tail(n: number): string[] {
    return this.lines.slice(Math.max(0, this.lines.length - Math.min(n, this.max)));
  }
}

export interface RunState {
  op: string | null;
  phase: Phase;
  /** run.py's hello: from then on the console's "=== [n/6]" lines are only log text. */
  hello: Record<string, unknown> | null;
  steps: StepRow[];
  current: string | null;
  buildplan: BuildPlan | null;
  msgs: { level: string; text: string; code?: string }[];
  error: ErrorInfo | null;
  cleanup: CleanupInfo | null;
  update: Record<string, unknown> | null;
  status: Record<string, unknown> | null;
  movedTo: string | null;
  done: { ok: boolean; exit: number; rebuild?: boolean; changed?: number } | null;
  exit: { code: number; sawDone: boolean } | null;
  /** A backend newer than this launcher (v > 1) was seen. */
  newer: boolean;
  started: number;
  ended: number | null;
  log: LogRing;
}

export type Input =
  | { kind: "start"; op: string; now: number }
  | { kind: "event"; ev: Record<string, unknown>; now: number }
  | { kind: "line"; text: string; now: number }
  | { kind: "exit"; code: number; sawDone: boolean; now: number };

export function initial(op: string | null = null, now = 0): RunState {
  return {
    op,
    phase: op ? "running" : "idle",
    hello: null,
    steps: [],
    current: null,
    buildplan: null,
    msgs: [],
    error: null,
    cleanup: null,
    update: null,
    status: null,
    movedTo: null,
    done: null,
    exit: null,
    newer: false,
    started: now,
    ended: null,
    log: new LogRing(),
  };
}

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function setStep(s: RunState, id: string, f: (r: StepRow) => StepRow): RunState {
  let found = false;
  const steps = s.steps.map((r) => {
    if (r.id !== id) return r;
    found = true;
    return f(r);
  });
  // a step the plan did not list (an update's relift: lift, patch): shown with its id
  if (!found) steps.push(f({ id, title: id, weight: 1, state: "todo" }));
  return { ...s, steps };
}

/** The console's step lines of kits older than the protocol ("=== [n/6] ...", "==> step"). */
const LEGACY_STEPS = ["game", "decrypt", "toolkit", "lift", "build"];
export function legacyStep(line: string): string | null {
  const m = line.trim().match(/^=== \[(\d+)\/\d+\]/);
  if (m) return ({ 1: "game", 2: "decrypt", 3: "toolkit", 4: "lift", 5: "lift" } as Record<number, string>)[Number(m[1])] ?? "build";
  const w = line.trim().match(/^==>\s+([a-z]+)/);
  return w && LEGACY_STEPS.includes(w[1]) ? w[1] : null;
}

function startStep(s: RunState, id: string, now: number): RunState {
  // a step that starts ends the one before it (the legacy lines have no "done")
  let t = s;
  if (t.current && t.current !== id) t = setStep(t, t.current, (r) => (r.state === "running" ? { ...r, state: "done", ended: now } : r));
  t = setStep(t, id, (r) => ({ ...r, state: "running", started: now, ended: undefined }));
  return { ...t, current: id };
}

function onEvent(s0: RunState, e: Record<string, unknown>, now: number): RunState {
  let s = s0;
  const v = num(e.v) ?? 1;
  if (v > 1 && !s.newer) s = { ...s, newer: true };
  const id = str(e.id);
  switch (e.ev) {
    case "hello": {
      s = { ...s, hello: e, op: str(e.op) ?? s.op };
      // the legacy adapter's rows go: the backend sends its own plan next
      const steps = s.steps.filter((r) => r.boot);
      return { ...s, steps, current: steps.some((r) => r.id === s.current) ? s.current : null };
    }
    case "plan": {
      const list = Array.isArray(e.steps) ? (e.steps as Record<string, unknown>[]) : [];
      const old = new Map(s.steps.map((r) => [r.id, r]));
      const rows: StepRow[] = list
        .filter((x) => typeof x?.id === "string")
        .map((x) => {
          const id = x.id as string;
          const prev = old.get(id);
          const st = x.state === "done" ? "done" : x.state === "skip" ? "skip" : "todo";
          const keep = prev && (prev.state === "running" || prev.state === "fail" || prev.state === "done");
          return {
            ...(prev ?? {}),
            id,
            title: str(x.title) ?? prev?.title ?? id,
            weight: Math.max(0, num(x.weight) ?? prev?.weight ?? 1),
            state: keep ? prev!.state : st,
            boot: x.boot === true || e.boot === true || undefined,
          };
        });
      // the launcher's bootstrap rows stay in front of the backend's plan
      const boot = e.boot === true ? [] : s.steps.filter((r) => r.boot && !rows.some((x) => x.id === r.id));
      return { ...s, steps: [...boot, ...rows] };
    }
    case "step": {
      if (!id) return s;
      const st = e.state;
      if (st === "start") return startStep(s, id, now);
      const map: Record<string, StepState> = { done: "done", skip: "skip", fail: "fail" };
      const ns = map[String(st)];
      if (!ns) return s;
      s = setStep(s, id, (r) => ({ ...r, state: ns, ended: now, why: str(e.why) ?? r.why }));
      return s.current === id ? { ...s, current: null } : s;
    }
    case "progress": {
      if (!id) return s;
      const done = num(e.done);
      const total = num(e.total);
      if (done === null) return s;
      return setStep(s, id, (r) => ({ ...r, done, total: total ?? undefined, unit: str(e.unit) ?? r.unit }));
    }
    case "download": {
      if (!id) return s;
      const done = num(e.done) ?? 0;
      const total = num(e.total);
      return setStep(s, id, (r) => {
        const prev = r.download;
        // bytes per second since the last event
        const dt = prev && r.dlAt !== undefined ? (now - r.dlAt) / 1000 : 0;
        const rate = prev && dt > 0.2 && done >= prev.done ? (done - prev.done) / dt : (prev?.rate ?? null);
        return { ...r, download: { name: str(e.name) ?? r.title, host: str(e.host) ?? "", done, total, rate }, dlAt: now };
      });
    }
    case "buildplan":
      return {
        ...s,
        buildplan: {
          compiles: num(e.compiles),
          minutes: num(e.minutes),
          jobs: num(e.jobs),
          big: e.big === true,
          text: str(e.text) ?? "",
          compiler: str(e.compiler) ?? undefined,
        },
      };
    case "msg":
      return { ...s, msgs: [...s.msgs, { level: str(e.level) ?? "info", text: str(e.text) ?? "", code: str(e.code) ?? undefined }] };
    case "error": {
      const { v: _v, t: _t, ev: _e, code, step, text, hint, ...extra } = e;
      const err: ErrorInfo = { code: str(code) ?? "internal", step: str(step), text: str(text) ?? "", hint: str(hint), extra };
      s = { ...s, error: err };
      if (err.step && s.steps.some((r) => r.id === err.step && r.state === "running")) s = setStep(s, err.step, (r) => ({ ...r, state: "fail", ended: now }));
      return s;
    }
    case "cleanup":
      return {
        ...s,
        cleanup: {
          freed: num(e.freed) ?? 0,
          items: Array.isArray(e.items) ? (e.items as CleanupItem[]) : [],
          deep: e.deep === true,
          dryRun: e.dry_run === true,
        },
      };
    case "update":
      return { ...s, update: e };
    case "status":
      return { ...s, status: e };
    case "moved":
      return { ...s, movedTo: str(e.to) };
    case "done": {
      const ok = e.ok === true;
      const exit = num(e.exit) ?? (ok ? 0 : 1);
      const done = { ok, exit, rebuild: typeof e.rebuild === "boolean" ? e.rebuild : undefined, changed: num(e.changed) ?? undefined };
      const phase: Phase = ok ? "done" : exit === 2 || s.error?.code === "cancelled" ? "cancelled" : "failed";
      // what was still running did not finish
      const steps = s.steps.map((r) => (r.state === "running" ? { ...r, state: (ok ? "done" : "fail") as StepState, ended: now } : r));
      return { ...s, done, phase, steps, current: null, ended: now };
    }
    default:
      return s;
  }
}

export function reduce(s: RunState, input: Input): RunState {
  switch (input.kind) {
    case "start":
      return initial(input.op, input.now);
    case "event": {
      const e = input.ev;
      if (!e || typeof e.ev !== "string") return s;
      return onEvent(s, e, input.now);
    }
    case "line": {
      s.log.push(input.text);
      if (!s.hello) {
        const id = legacyStep(input.text);
        if (id) {
          let t = s;
          if (!t.steps.some((r) => !r.boot)) t = { ...t, steps: [...t.steps, ...LEGACY_STEPS.map((x) => ({ id: x, title: x, weight: x === "build" ? 55 : x === "lift" ? 15 : x === "game" ? 12 : 2, state: "todo" as StepState }))] };
          return startStep(t, id, input.now);
        }
      }
      return s;
    }
    case "exit": {
      const exit = { code: input.code, sawDone: input.sawDone };
      if (s.done) return { ...s, exit };
      // no done: a crash (or a kit older than the protocol, whose exit code is all there is)
      if (!s.hello && !s.steps.some((r) => r.boot) && s.steps.length) {
        const ok = input.code === 0;
        const steps = s.steps.map((r) => (r.state === "running" ? { ...r, state: (ok ? "done" : "fail") as StepState, ended: input.now } : r));
        return { ...s, exit, steps, current: null, ended: input.now, phase: ok ? "done" : "failed", done: { ok, exit: input.code } };
      }
      const steps = s.steps.map((r) => (r.state === "running" ? { ...r, state: "fail" as StepState, ended: input.now } : r));
      const err: ErrorInfo = { code: "crashed", step: s.current, text: `The setup stopped unexpectedly (exit code ${hex(input.code)}).`, hint: null, extra: { exit: input.code, why: crashHint(input.code) } };
      return { ...s, exit, steps, current: null, ended: input.now, phase: "crashed", error: err };
    }
  }
}

export function hex(code: number): string {
  return code > 255 || code < 0 ? "0x" + (code >>> 0).toString(16).toUpperCase() : String(code);
}

/** 0xC0000409 (stack buffer overrun: often an antivirus hooking the process) and 0xC0000005
 *  (access violation: memory or antivirus) get a hint. */
export function crashHint(code: number): "av" | "memory" | null {
  const c = code >>> 0;
  if (c === 0xc0000409) return "av";
  if (c === 0xc0000005) return "memory";
  return null;
}

/** How far a step is (0..1): its done/total, its download, 1 when finished. */
export function stepFraction(r: StepRow): number {
  if (r.state === "done" || r.state === "skip") return 1;
  if (r.download && r.download.total) return Math.min(1, r.download.done / r.download.total);
  if (r.total && r.done !== undefined) return Math.min(1, r.done / r.total);
  return 0;
}

/** The whole run (0..1), weighted by the plan's step weights. */
export function fraction(s: RunState): number {
  const total = s.steps.reduce((a, r) => a + r.weight, 0);
  // only the launcher's bootstrap so far (the backend's plan comes after it): it is a small part
  // of the whole, so the bar does not fill up and then drop back
  if (s.op !== "bootstrap" && s.steps.length && s.steps.every((r) => r.boot)) {
    return (0.015 * s.steps.reduce((a, r) => a + r.weight * stepFraction(r), 0)) / total;
  }
  if (!total) return s.phase === "done" ? 1 : 0;
  const done = s.steps.reduce((a, r) => a + r.weight * stepFraction(r), 0);
  return done / total;
}

/** The share of the work this run has done (steps done before it started do not count). */
function runFraction(s: RunState): { did: number; left: number } {
  let did = 0;
  let left = 0;
  for (const r of s.steps) {
    const f = stepFraction(r);
    const before = r.started === undefined && (r.state === "done" || r.state === "skip");
    if (before) continue;
    did += r.weight * f;
    left += r.weight * (1 - f);
  }
  return { did, left };
}

/** Minutes left from the time so far and the share this run has done; null in the first 5%. */
export function etaMinutes(s: RunState, now: number): number | null {
  if (s.phase !== "running") return null;
  const { did, left } = runFraction(s);
  const all = did + left;
  if (!all || did / all < 0.05) return null;
  const el = (now - s.started) / 60000;
  if (el <= 0) return null;
  return (el / did) * left;
}

/** The step to show the error under, and its title. */
export function failedStep(s: RunState): StepRow | null {
  const id = s.error?.step;
  return s.steps.find((r) => r.id === id) ?? s.steps.find((r) => r.state === "fail") ?? null;
}

/** What the screens do after a run ends. */
export type Next = "finished" | "error" | "cancelled" | "plan-card" | "build" | "idle";

/** update --install: "rebuild" decides whether a build must follow (always as a new process). */
export function afterRun(s: RunState): Next {
  if (s.phase === "cancelled") return "cancelled";
  if (s.phase === "failed" || s.phase === "crashed") return "error";
  if (s.phase !== "done") return "idle";
  if (s.op === "update") return s.done?.rebuild ? "plan-card" : "finished";
  return "finished";
}

/** Feed a whole fixture (src/setup/fixtures: `@@DS {...}`, `@@EXIT {...}`, text) to the reducer. */
export function parseFixture(text: string): Input[] {
  const out: Input[] = [];
  let i = 0;
  for (const raw of text.split(/\r\n|\n|\r/)) {
    if (raw === "" && i > 0) continue;
    const now = 1000 * ++i;
    if (raw.startsWith("@@EXIT ")) {
      const x = JSON.parse(raw.slice(7));
      out.push({ kind: "exit", code: x.code, sawDone: x.sawDone, now });
      continue;
    }
    if (raw.startsWith("@@DS ")) {
      try {
        const ev = JSON.parse(raw.slice(5));
        if (ev && typeof ev === "object" && !Array.isArray(ev) && typeof ev.ev === "string") {
          out.push({ kind: "event", ev, now: typeof ev.t === "number" ? ev.t * 1000 : now });
          continue;
        }
      } catch {
        /* text */
      }
    }
    if (raw !== "") out.push({ kind: "line", text: raw, now });
  }
  return out;
}

export function replay(inputs: Input[], op: string | null = null, start = 0): RunState {
  let s = initial(op, start || (inputs[0]?.now ?? 0));
  for (const x of inputs) s = reduce(s, x);
  return s;
}

/** The state a run had, rebuilt from logs/setup_events.jsonl's events (Resume). */
export function fromEvents(events: Record<string, unknown>[]): RunState {
  const op = typeof events[0]?.op === "string" ? (events[0].op as string) : null;
  return replay(
    events.map((ev, i) => ({ kind: "event" as const, ev, now: typeof ev.t === "number" ? ev.t * 1000 : i * 1000 })),
    op,
  );
}
