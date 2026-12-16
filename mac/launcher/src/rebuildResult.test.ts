// @vitest-environment happy-dom
import { beforeEach, describe, expect, it } from "vitest";
import { compileFraction, compileTotal, logTail, nothingCompiled, outcomeOf, renderRebuildResult } from "./rebuildResult";
import { setLang, t } from "./i18n";

beforeEach(() => setLang("en"));

// what an older kit's BUILD.bat printed for the player who saw "nothing happen" (3 s, nothing to compile)
const NOTHING = [
  "$ cd D:\\DemonsSouls && BUILD.bat deps venv decrypt toolkit lift build",
  "  patches: up to date",
  "  compiling ...  -  0:00\r  compiling 1/2 (50%)  -  0:01\r  compiling 2/2 (100%)  -  0:02     ",
  "",
  "  built D:\\DemonsSouls\\build_opt\\DemonsSoulsRecomp.exe",
];
const BIG = ["  compiling 12/322 (3%)  -  0:40\r  compiling 322/322 (100%)  -  41:12", "  built x.exe"];
const FAILED = [...Array.from({ length: 30 }, (_, i) => `line ${i}`), "FAILED: gen/chunk_042.c.obj", "gen/chunk_042.c(17): error: use of undeclared identifier 'r3'", "  build FAILED"];
const acts = () => {
  const calls: string[] = [];
  return { calls, a: { cancel: () => calls.push("cancel"), copyLog: () => calls.push("copy"), showLog: () => calls.push("log"), dismiss: () => calls.push("dismiss") } };
};
const box = () => {
  document.body.innerHTML = '<div id="r" class="card hidden"></div>';
  return document.getElementById("r")!;
};

describe("what the output says about the build", () => {
  it("counts from build.py's progress line, ninja's own lines, and no work to do", () => {
    expect(compileTotal(NOTHING)).toBe(2);
    expect(compileTotal(BIG)).toBe(322);
    expect(compileTotal(["[1/5] Building C object a.obj", "[5/5] Linking x.exe"])).toBe(5);
    expect(compileTotal(["ninja: no work to do."])).toBe(0);
    expect(compileTotal(["=== [3/6] Recompile", "built"])).toBeNull();
  });
  it("how far the compile is, from its last progress line", () => {
    expect(compileFraction(["  patches: up to date"])).toBeNull();
    expect(compileFraction(["  compiling ...  -  0:00\r  compiling 80/322 (24%)  -  0:10", "a warning"])).toBeCloseTo(80 / 322);
    expect(compileFraction(["[3/4] Building C object a.obj"])).toBe(0.75);
  });
  it("nothing (or the one file and the link) is 'nothing needed recompiling'", () => {
    expect(nothingCompiled({ secs: 3, compiled: 2 })).toBe(true);
    expect(nothingCompiled({ secs: 3, compiled: 0 })).toBe(true);
    expect(nothingCompiled({ secs: 2400, compiled: 322 })).toBe(false);
    expect(nothingCompiled({ secs: 4, compiled: null })).toBe(true);
    expect(nothingCompiled({ secs: 600, compiled: null })).toBe(false);
  });
  it("the tail folds \\r redraws and drops blank lines", () => {
    expect(logTail(NOTHING, 2)).toEqual(["  compiling 2/2 (100%)  -  0:02", "  built D:\\DemonsSouls\\build_opt\\DemonsSoulsRecomp.exe"]);
    expect(logTail(FAILED).length).toBe(12);
  });
});

describe("the result card", () => {
  it("success with nothing to compile: rebuilt, how long, nothing needed recompiling", () => {
    const b = box();
    const o = outcomeOf(0, false, 3.2, NOTHING);
    expect(o).toEqual({ kind: "done", secs: 3.2, compiled: 2 });
    renderRebuildResult(b, o, acts().a);
    expect(b.classList.contains("hidden")).toBe(false);
    expect(b.className).toContain("rebuild-ok");
    expect(b.querySelector("h3")!.textContent).toBe("The game is rebuilt");
    expect(b.textContent).toContain("Finished in 0:03.");
    expect(b.querySelector(".rebuild-compiled")!.textContent).toBe("Nothing needed recompiling: the game was already up to date.");
  });
  it("a real build says how many steps ran", () => {
    const b = box();
    renderRebuildResult(b, outcomeOf(0, false, 2472, BIG), acts().a);
    expect(b.textContent).toContain("Finished in 41:12.");
    expect(b.querySelector(".rebuild-compiled")!.textContent).toBe("322 build steps ran.");
  });
  it("cancelled", () => {
    const b = box();
    renderRebuildResult(b, outcomeOf(1, true, 75, BIG), acts().a);
    expect(b.dataset.kind).toBe("cancelled");
    expect(b.querySelector("h3")!.textContent).toBe("The rebuild was cancelled");
    expect(b.textContent).toContain("Stopped after 1:15.");
  });
  it("failed: exit code, the last log lines, Copy log", () => {
    const b = box();
    const x = acts();
    renderRebuildResult(b, outcomeOf(1, false, 61, FAILED), x.a);
    expect(b.className).toContain("rebuild-bad");
    expect(b.querySelector("h3")!.textContent).toBe("The rebuild failed");
    expect(b.textContent).toContain("exit code 1 after 1:01");
    const tail = b.querySelector(".rebuild-tail")!.textContent!;
    expect(tail.split("\n").length).toBe(12);
    expect(tail).toContain("error: use of undeclared identifier 'r3'");
    b.querySelector<HTMLButtonElement>(".rebuild-copy")!.click();
    expect(x.calls).toEqual(["copy"]);
  });
  it("could not start: the reason", () => {
    const b = box();
    renderRebuildResult(b, { kind: "startFailed", error: "the game is running: close it before rebuilding" }, acts().a);
    expect(b.querySelector("h3")!.textContent).toBe("The rebuild could not start");
    expect(b.textContent).toContain("the game is running");
  });
  it("running: updated in place (Cancel stays the same button), then Close hides nothing until dismissed", () => {
    const b = box();
    const x = acts();
    renderRebuildResult(b, { kind: "running", secs: 1, pct: 5 }, x.a);
    const cancel = b.querySelector<HTMLButtonElement>("button.danger")!;
    renderRebuildResult(b, { kind: "running", secs: 2, pct: 40 }, x.a);
    expect(b.querySelector("button.danger")).toBe(cancel);
    expect(b.textContent).toContain("40% · 0:02 so far");
    renderRebuildResult(b, { kind: "running", secs: 3, pct: null }, x.a);
    expect(b.querySelector(".rebuild-running-text")!.textContent).toBe("0:03 so far. The steps and the full log are further down this page.");
    cancel.click();
    expect(x.calls).toEqual(["cancel"]);
    renderRebuildResult(b, null, x.a);
    expect(b.classList.contains("hidden")).toBe(true);
  });
  it("Portuguese", () => {
    setLang("pt-BR");
    const b = box();
    renderRebuildResult(b, outcomeOf(0, false, 3, NOTHING), acts().a);
    expect(b.querySelector("h3")!.textContent).toBe("O jogo foi recompilado");
    expect(b.textContent).toContain("Nada precisava ser recompilado");
    for (const k of ["rb.running", "rb.runningText", "rb.runningTextNoPct", "rb.done", "rb.doneText", "rb.nothing", "rb.compiled", "rb.cancelled", "rb.cancelledText", "rb.failed", "rb.failedText", "rb.startFailed", "rb.showLog", "rb.dismiss"] as const) {
      const pt = t(k);
      setLang("en");
      expect(pt, k).not.toBe(t(k));
      setLang("pt-BR");
    }
  });
});
