import { describe, expect, it } from "vitest";
import { afterRun, crashHint, etaMinutes, fraction, fromEvents, hex, initial, legacyStep, parseFixture, reduce, replay, stepFraction } from "./model";
import full from "./fixtures/full_install.jsonl?raw";
import resume from "./fixtures/resume.jsonl?raw";
import checkSpace from "./fixtures/check_disk_space.jsonl?raw";
import cancel from "./fixtures/cancel_build.jsonl?raw";
import crash from "./fixtures/crash.jsonl?raw";
import updateInstall from "./fixtures/update_install.jsonl?raw";
import planOnly from "./fixtures/build_plan_only.jsonl?raw";
import buildAfter from "./fixtures/build_after_update.jsonl?raw";
import unknown from "./fixtures/unknown_step.jsonl?raw";
import network from "./fixtures/network_error.jsonl?raw";
import legacy from "./fixtures/legacy_kit.jsonl?raw";

const run = (text: string, op: string) => replay(parseFixture(text), op);
const states = (text: string, op: string) => {
  let s = initial(op, 0);
  const out = [s];
  for (const x of parseFixture(text)) out.push((s = reduce(s, x)));
  return out;
};

describe("a full install", () => {
  const s = run(full, "install");
  it("ends done with every step done, the bootstrap's in front", () => {
    expect(s.phase).toBe("done");
    expect(s.steps.map((r) => r.id)).toEqual(["python", "git", "venv", "game", "decrypt", "toolkit", "lift", "patch", "compiler", "build", "launcher", "cleanup"]);
    expect(s.steps.every((r) => r.state === "done")).toBe(true);
    expect(s.steps[0].boot && s.steps[1].boot).toBe(true);
    expect(fraction(s)).toBe(1);
    expect(afterRun(s)).toBe("finished");
    expect(s.error).toBeNull();
  });
  it("keeps the downloads, the build plan and the cleanup", () => {
    expect(s.steps[0].download).toMatchObject({ host: "api.nuget.org", done: 15728640, total: 15728640 });
    expect(s.buildplan?.compiles).toBe(322);
    expect(s.cleanup?.freed).toBe(1380002048);
    expect(s.cleanup?.items.filter((i) => i.action === "kept").length).toBe(3);
    expect(s.log.lines).toContain("[12/330] Building C object port/CMakeFiles/x.c.obj");
  });
  it("moves forward and has an ETA only after 5%", () => {
    const all = states(full, "install");
    const fr = all.map(fraction);
    for (let i = 1; i < fr.length; i++) expect(fr[i]).toBeGreaterThanOrEqual(fr[i - 1] - 1e-9);
    const early = all.find((x) => x.steps.length > 3 && fraction(x) > 0 && fraction(x) < 0.05)!;
    expect(etaMinutes(early, early.started + 60000)).toBeNull();
    const mid = all.find((x) => fraction(x) > 0.3 && x.phase === "running")!;
    expect(etaMinutes(mid, mid.started + 600000)).toBeGreaterThan(0);
  });
  it("the plan replaces the bootstrap's but keeps its rows", () => {
    const afterPlan = all(full).find((x) => x.steps.some((r) => r.id === "venv"))!;
    expect(afterPlan.steps.slice(0, 2).map((r) => [r.id, r.state])).toEqual([
      ["python", "done"],
      ["git", "done"],
    ]);
  });
});

function all(text: string) {
  return states(text, "install");
}

describe("a resume", () => {
  const s = run(resume, "install");
  it("shows the done steps as done, and the failure where it happened", () => {
    const st = Object.fromEntries(s.steps.map((r) => [r.id, r.state]));
    expect(st).toMatchObject({ venv: "skip", game: "done", decrypt: "done", toolkit: "done", lift: "done", patch: "fail", build: "todo" });
    expect(s.phase).toBe("failed");
    expect(s.error).toMatchObject({ code: "patch_failed", step: "patch" });
    expect(afterRun(s)).toBe("error");
  });
  it("counts only this run's work in the ETA", () => {
    const mid = states(resume, "install").find((x) => x.steps.find((r) => r.id === "lift")?.done === 64)!;
    // lift half done; the steps done before this run do not count as this run's progress
    expect(etaMinutes(mid, mid.started + 10 * 60000)).not.toBeNull();
  });
  it("rebuilt from setup_events.jsonl it equals the live run", () => {
    const events = parseFixture(resume).flatMap((x) => (x.kind === "event" ? [x.ev] : []));
    const a = fromEvents(events);
    const pick = (x: typeof s) => ({ steps: x.steps.map(({ dlAt: _d, ...r }) => r), phase: x.phase, error: x.error, done: x.done, op: x.op });
    expect(pick(a)).toEqual(pick(s));
  });
});

describe("check with too little space", () => {
  const s = run(checkSpace, "check");
  it("has the disc card and the disk_space error with its numbers", () => {
    expect(s.status?.image).toMatchObject({ region: "EU", serial: "BLES-00932", encrypted: true, key_found: "none" });
    expect(s.error?.code).toBe("disk_space");
    expect(s.error?.extra).toMatchObject({ need: 15032385536, free: 9663676416, drive: "D:" });
    expect(s.phase).toBe("failed");
  });
});

describe("cancel in the middle of the build", () => {
  const s = run(cancel, "build");
  it("is cancelled, not an error", () => {
    expect(s.phase).toBe("cancelled");
    expect(afterRun(s)).toBe("cancelled");
    expect(s.steps.find((r) => r.id === "build")?.state).toBe("fail");
    expect(s.done?.exit).toBe(2);
  });
});

describe("a crash with no done", () => {
  const s = run(crash, "install");
  it("is crashed with the exit code and the antivirus hint", () => {
    expect(s.phase).toBe("crashed");
    expect(s.error?.code).toBe("crashed");
    expect(s.error?.extra).toMatchObject({ exit: 0xc0000409, why: "av" });
    expect(s.steps.some((r) => r.state === "running")).toBe(false);
    expect(s.steps.find((r) => r.id === "lift")?.state).toBe("fail");
  });
  it("hints", () => {
    expect(crashHint(0xc0000005)).toBe("memory");
    expect(crashHint(-1073740791)).toBe("av");
    expect(crashHint(1)).toBeNull();
    expect(hex(0xc0000409)).toBe("0xC0000409");
    expect(hex(1)).toBe("1");
  });
});

describe("an update, then a separate build", () => {
  const up = run(updateInstall, "update");
  it("the update never builds; rebuild asks for the plan card", () => {
    expect(up.phase).toBe("done");
    expect(up.done).toMatchObject({ rebuild: true, changed: 12 });
    expect(up.steps.map((r) => r.id)).not.toContain("build");
    expect(afterRun(up)).toBe("plan-card");
  });
  it("build --plan-only gives the card's numbers", () => {
    const p = run(planOnly, "build");
    expect(p.phase).toBe("done");
    expect(p.buildplan).toMatchObject({ compiles: 3, minutes: 2, big: false });
    expect(p.hello?.kit).toBe("v1.9.1");
  });
  it("then the build is a new run of its own", () => {
    const b = run(buildAfter, "build");
    expect(b.phase).toBe("done");
    expect(b.steps.find((r) => r.id === "build")?.state).toBe("done");
    expect(afterRun(b)).toBe("finished");
  });
  it("no rebuild: finished straight away", () => {
    const text = updateInstall.replace('"rebuild":true', '"rebuild":false');
    expect(afterRun(run(text, "update"))).toBe("finished");
  });
});

describe("an unknown step id and a newer backend", () => {
  const s = run(unknown, "build");
  it("is shown with its title and counted", () => {
    const r = s.steps.find((x) => x.id === "shaders")!;
    expect(r.title).toBe("Precompile shaders");
    expect(r.state).toBe("done");
    expect(s.newer).toBe(true);
    expect(s.phase).toBe("done");
  });
  it("a step outside the plan is added (an update's relift)", () => {
    let t = run(unknown, "build");
    t = reduce({ ...t, phase: "running", done: null }, { kind: "event", ev: { v: 1, ev: "step", id: "lift", state: "start" }, now: 1 });
    expect(t.steps[t.steps.length - 1]).toMatchObject({ id: "lift", title: "lift", state: "running" });
  });
});

describe("no network", () => {
  const s = run(network, "install");
  it("names the host", () => {
    expect(s.error).toMatchObject({ code: "network", step: "compiler" });
    expect(s.error?.extra.host).toBe("github.com");
    expect(s.steps.find((r) => r.id === "compiler")?.download?.done).toBe(104857600);
    expect(stepFraction(s.steps.find((r) => r.id === "compiler")!)).toBeCloseTo(104857600 / 293601280);
  });
});

describe("a kit older than the protocol", () => {
  it("its console lines become steps until a hello", () => {
    expect(legacyStep("=== [1/6] Extracting")).toBe("game");
    expect(legacyStep("=== [5/6] x")).toBe("lift");
    expect(legacyStep("=== [6/6] x")).toBe("build");
    expect(legacyStep("==> toolkit")).toBe("toolkit");
    expect(legacyStep("hello")).toBeNull();
    const s = run(legacy, "install");
    expect(s.phase).toBe("done");
    expect(s.steps.filter((r) => r.state === "done").map((r) => r.id)).toEqual(["game", "decrypt", "lift", "build"]);
    expect(s.steps.find((r) => r.id === "toolkit")?.state).toBe("todo");
  });
  it("after hello the same lines are only text", () => {
    let s = reduce(initial("install", 0), { kind: "event", ev: { v: 1, ev: "hello", op: "install" }, now: 1 });
    s = reduce(s, { kind: "line", text: "=== [1/6] Extracting", now: 2 });
    expect(s.steps).toEqual([]);
    expect(s.log.lines).toEqual(["=== [1/6] Extracting"]);
  });
});

describe("garbage", () => {
  it("bad JSON and odd events are ignored, never thrown", () => {
    const inputs = parseFixture('@@DS {"ev":\n@@DS []\n@@DS {"v":1,"ev":"step"}\n@@DS {"v":1,"ev":"progress","id":"x"}\n@@DS {"v":1,"ev":"plan","steps":"no"}\n');
    const s = replay(inputs, "install");
    expect(s.log.lines.length).toBe(2);
    expect(s.steps).toEqual([]);
  });
  it("the log keeps the last 20k lines", () => {
    let s = initial("build", 0);
    for (let i = 0; i < 25000; i++) s = reduce(s, { kind: "line", text: String(i), now: i });
    expect(s.log.tail(20000).length).toBe(20000);
    expect(s.log.tail(1)).toEqual(["24999"]);
    expect(s.log.lines.length).toBeLessThanOrEqual(21000);
  });
});
