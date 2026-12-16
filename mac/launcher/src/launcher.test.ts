// @vitest-environment happy-dom
// The launcher as a whole (main.ts on index.html, the backend stubbed), and REPORT.bat's end.
import { beforeAll, describe, expect, it, vi } from "vitest";
import html from "../index.html?raw";
import { createSaver } from "./saver";
import { numberSteps } from "./steps";

const calls: [string, Record<string, unknown> | undefined][] = [];
const slot = { name: "BLUS30443DEMONSS005", kind: "save", title: "", subtitle: "Hero", detail: "", modified: 1, bytes: 1, path: "p", icon: null, hash: "" };
const game = { root: null, title: "", titleId: "", appVer: "", image: null, ours: false, extracted: false };
const status = {
  builds: null, game, icon: null, background: null, lastSave: null, savesDir: null, gameRunning: false, otherGameRunning: false,
  rebuildRunning: false, dataRoot: "", hostSupported: true, os: "windows", osName: "Windows", appBundle: null, finderIcon: false,
  version: "1", features: [], ffmpeg: null,
};
const settings = {
  uiLang: "en", gameCopy: "random", coop: "off", coopJoin: "", randomHp: "", fps: "auto", extraEnv: "", portDir: "", display: "",
  lutPath: "", mods: [], uiOpen: [], rebuildSteps: [], install: {}, aniso: 0, aa: "", sharpen: 0, gamma: 1, vibrance: 0, contrast: 1,
  vignette: 0, grain: 0, lutStrength: 1, mouseSens: 1, mouseDeadzone: 0, rumbleStrength: 100, saveBackupsKeep: 10, jobs: 0,
};
const answers: Record<string, unknown> = {
  get_settings: settings,
  get_status: status,
  random_runs: { runs: [{ number: 1, mode: "items", hp: "" }, { number: 2, mode: "items", hp: "" }], last: 1 },
  win_keys: { actions: [["roll", ["SPACE", ""]]], byLetter: false, moved: null, editable: true },
  saves_overview: { port: [slot], rpcs3: [], rpcs3Users: [], rpcs3User: "", backups: [], portDir: "", rpcs3Dir: "", backupsDir: "", gameRunning: false, rpcs3Running: false, run: 2, runNew: false },
  list_trophies: { commId: "", title: "", trophies: [], run: 2 },
  saves_backup: null,
  save_settings: null,
  launch_preview: "",
};
vi.mock("@tauri-apps/api/core", () => ({
  invoke: (cmd: string, args?: Record<string, unknown>) => {
    calls.push([cmd, args]);
    return cmd in answers ? Promise.resolve(answers[cmd]) : Promise.reject(new Error(cmd));
  },
}));
vi.mock("@tauri-apps/api/event", () => ({ listen: () => Promise.resolve(() => {}) }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ ask: () => Promise.resolve(false), open: () => Promise.resolve(null), save: () => Promise.resolve(null) }));

const wait = (ms = 50) => new Promise((r) => setTimeout(r, ms));
const byId = <T extends HTMLElement = HTMLSelectElement>(id: string) => document.getElementById(id) as T;
const change = (id: string, value: string) => {
  byId(id).value = value;
  byId(id).dispatchEvent(new Event("change"));
};
const argsOf = (cmd: string) => calls.filter((c) => c[0] === cmd).slice(-1)[0]?.[1];

describe("the launcher", () => {
  beforeAll(async () => {
    document.body.innerHTML = html.slice(html.indexOf("<body"), html.indexOf("</body>")).replace(/^<body[^>]*>|<script [^>]*><\/script>/g, "");
    // the test environment has no global `new Option()`
    vi.stubGlobal("Option", function (text = "", value = text) {
      return Object.assign(document.createElement("option"), { textContent: text, value });
    });
    await import("./main");
    await wait(200);
  });

  it("reads the status again after Co-op is changed", async () => {
    change("game-copy", "game");
    await wait(400);
    calls.length = 0;
    change("coop", "host");
    await wait(400);
    expect(calls.map((c) => c[0])).toEqual(expect.arrayContaining(["save_settings", "get_status"]));
    change("game-copy", "random");
    await wait(400);
  });

  it("numbers the Updates cards from 1 on Windows", () => {
    expect(byId("card-prereqs").classList.contains("hidden")).toBe(true);
    const no = (id: string) => byId(id).querySelector(".step-no")!.textContent;
    expect([no("card-port"), no("card-run")]).toEqual(["1", "2"]);
  });

  it("writes the Windows key table again in the new language", async () => {
    expect(byId("win-keys").textContent).toContain("Roll / back");
    change("ui-lang", "pt-BR");
    await wait();
    expect(byId("win-keys").textContent).toContain("Rolar / voltar");
    change("ui-lang", "en");
    await wait();
  });

  it("shows, names and acts on the Run box's run in Saves and trophies", async () => {
    change("random-run", "2");
    calls.length = 0;
    document.querySelector<HTMLElement>('.nav[data-view="saves"]')!.click();
    await wait();
    expect(argsOf("saves_overview")).toMatchObject({ run: 2 });
    expect(argsOf("list_trophies")).toEqual({ run: 2 });
    expect(byId("saves-run").textContent).toContain("run 2");
    expect(byId("trophy-run").textContent).toContain("run 2");
    byId("saves-backup-all").click();
    await wait();
    expect(argsOf("saves_backup")).toMatchObject({ run: 2 });
  });
});

describe("persist", () => {
  it("keeps an earlier call's follow-up when a later one has none", async () => {
    const saves = vi.fn(() => Promise.resolve());
    const after = vi.fn();
    const persist = createSaver(saves, () => {}, 5);
    persist(after);
    persist();
    await wait();
    expect([saves.mock.calls.length, after.mock.calls.length]).toEqual([1, 1]);
  });
});

describe("numberSteps", () => {
  it("skips hidden cards", () => {
    const d = document.createElement("div");
    d.innerHTML = ["card step hidden", "card step", "card step"].map((c) => `<div class="${c}"><span class="step-no">9</span></div>`).join("");
    numberSteps(d);
    expect(d.textContent).toBe("912");
  });
});

describe("REPORT.bat", () => {
  it("ends before the network-folder message, with CRLF lines", async () => {
    // (vite does not serve a .bat; the tests run in mac/launcher)
    const fs = await import("node:fs" as string);
    const report: string = fs.readFileSync("../../REPORT.bat", "utf8");
    const body = report.slice(report.indexOf("\n:ds_local"), report.indexOf("\n:ds_unc_failed"));
    expect(body.trimEnd().split(/\r?\n/).slice(-1)[0]).toMatch(/^exit \/b /);
    expect(report.split("\n").slice(0, -1).every((l) => l.endsWith("\r"))).toBe(true);
  });
});
