// @vitest-environment happy-dom
import { beforeEach, describe, expect, it } from "vitest";
import { setLang, setOs } from "../i18n";
import { Api } from "../setup/controller";
import { AndroidPage } from "./page";
import { AndroidStatus } from "./model";

type Handler = (p: never) => void;

function fake(status: () => AndroidStatus, answers: { confirm?: boolean } = {}) {
  const handlers: Record<string, Handler[]> = {};
  const calls: { cmd: string; args?: Record<string, unknown> }[] = [];
  const confirms: string[] = [];
  const api: Api = {
    invoke: async (cmd, args) => {
      calls.push({ cmd, args });
      if (cmd === "android_status") return status() as never;
      if (cmd === "setup_report") return "REPORT" as never;
      return undefined as never;
    },
    listen: async (event, cb) => {
      (handlers[event] ??= []).push(cb as Handler);
      return () => undefined;
    },
    pickFile: async () => null,
    pickFolder: async () => null,
    saveFile: async () => null,
    confirm: async (text) => {
      confirms.push(text);
      return answers.confirm ?? true;
    },
    copy: async () => undefined,
    setTitle: () => undefined,
    now: () => 1000,
  };
  const emit = (event: string, p: unknown) => (handlers[event] ?? []).forEach((h) => h(p as never));
  return { api, calls, confirms, emit };
}

const base: AndroidStatus = { supported: true, kit: true, kitReady: true, adb: "adb.exe", devices: [], apkBuilt: false, needsTools: true };
const phone = { serial: "A1", state: "device", model: "Pixel 10" };
const text = (root: HTMLElement) => root.textContent ?? "";

async function page(status: AndroidStatus, answers = {}) {
  const f = fake(() => status, answers);
  const root = document.createElement("div");
  document.body.append(root);
  const p = new AndroidPage(f.api, root);
  await p.init();
  await p.refresh();
  p.hide();
  return { p, root, ...f };
}

describe("the Android page", () => {
  beforeEach(() => {
    document.body.replaceChildren();
    setLang("en");
    setOs("windows");
  });

  it("waits for the cable with the USB debugging steps folded", async () => {
    const { p, root } = await page(base);
    expect(root.dataset.screen).toBe("waiting");
    expect(text(root)).toContain("Connect the phone");
    expect(root.querySelector("details.android-usb")).not.toBeNull();
    expect(text(root)).toContain("Build number 7 times");
    expect(root.querySelector(".android-install")).toBeNull();
    p.hide();
  });

  it("asks for the permission on the phone", async () => {
    const { root } = await page({ ...base, devices: [{ ...phone, state: "unauthorized" }] });
    expect(root.dataset.screen).toBe("unauthorized");
    expect(text(root)).toContain("Allow USB debugging?");
  });

  it("shows the model and one button when a phone is there", async () => {
    const { root } = await page({ ...base, devices: [phone] });
    expect(root.dataset.screen).toBe("ready");
    expect(text(root)).toContain("Pixel 10 is connected");
    const b = root.querySelector<HTMLButtonElement>(".android-install")!;
    expect(b.textContent).toBe("Install on my phone");
    expect(text(root)).toContain("1.5 GB");
  });

  it("the first install asks once what is downloaded, then starts with the licence accepted", async () => {
    const { p, root, calls, confirms } = await page({ ...base, devices: [phone] });
    root.querySelector<HTMLButtonElement>(".android-install")!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(confirms).toHaveLength(1);
    expect(confirms[0]).toContain("1.5 GB");
    expect(confirms[0]).toContain("Nothing is installed on this PC");
    expect(confirms[0]).toContain("licence");
    const start = calls.find((c) => c.cmd === "setup_start")!;
    expect(start.args).toEqual({ req: { op: "android", args: ["--accept-android-licence", "--serial", "A1"], lowPriority: false } });
    expect(p.screen).toBe("running");
  });

  it("does not start when the dialog is declined", async () => {
    const { root, calls } = await page({ ...base, devices: [phone] }, { confirm: false });
    root.querySelector<HTMLButtonElement>(".android-install")!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(calls.some((c) => c.cmd === "setup_start")).toBe(false);
    expect(root.dataset.screen).toBe("ready");
  });

  it("with the tools there it starts at once, no dialog", async () => {
    const { root, calls, confirms } = await page({ ...base, devices: [phone], needsTools: false, apkBuilt: true });
    expect(text(root)).toContain("already built");
    root.querySelector<HTMLButtonElement>(".android-install")!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(confirms).toHaveLength(0);
    expect(calls.find((c) => c.cmd === "setup_start")!.args).toEqual({ req: { op: "android", args: ["--serial", "A1"], lowPriority: false } });
  });

  it("shows the steps and a percentage while it runs, then the done screen", async () => {
    const { p, root, emit } = await page({ ...base, devices: [phone], needsTools: false });
    await p.install();
    emit("android-event", { v: 1, ev: "plan", op: "android", steps: [{ id: "tools", title: "t", weight: 50, state: "todo" }, { id: "build", title: "b", weight: 50, state: "todo" }] });
    emit("android-event", { v: 1, ev: "step", id: "tools", state: "done" });
    emit("android-event", { v: 1, ev: "step", id: "build", state: "start" });
    emit("android-event", { v: 1, ev: "progress", id: "build", done: 50, total: 100, unit: "files" });
    expect(root.dataset.screen).toBe("running");
    expect(text(root)).toContain("Installing on Pixel 10");
    expect(root.querySelector(".android-pct")!.textContent).toBe("75%");
    expect(text(root)).toContain("Build the game for Android");
    expect(root.querySelector(".android-cancel")).not.toBeNull();
    emit("android-event", { v: 1, ev: "step", id: "build", state: "done" });
    emit("android-event", { v: 1, ev: "done", ok: true, exit: 0 });
    emit("android-exit", { code: 0, sawDone: true });
    await new Promise((r) => setTimeout(r, 0));
    expect(root.dataset.screen).toBe("done");
    expect(text(root)).toContain("Installed on Pixel 10");
    expect(text(root)).toContain("press PLAY");
    p.hide();
  });

  it("a failed build shows the plain explanation and the report button", async () => {
    const { p, root, emit, calls } = await page({ ...base, devices: [phone], needsTools: false });
    await p.install();
    emit("android-event", { v: 1, ev: "error", code: "build_failed", step: "build", text: "ninja stopped" });
    emit("android-event", { v: 1, ev: "done", ok: false, exit: 1 });
    emit("android-exit", { code: 1, sawDone: true });
    await new Promise((r) => setTimeout(r, 0));
    expect(root.dataset.screen).toBe("error");
    expect(text(root)).toContain("The build failed");
    expect(root.querySelector(".android-again")).not.toBeNull();
    root.querySelector<HTMLButtonElement>(".android-copy-report")!.click();
    await new Promise((r) => setTimeout(r, 0));
    const rep = calls.find((c) => c.cmd === "setup_report")!;
    expect((rep.args!.input as { code: string; op: string }).code).toBe("build_failed");
    expect((rep.args!.input as { op: string }).op).toBe("android");
    p.hide();
  });

  it("a phone that went missing mid-run goes back to the cable screen with a note", async () => {
    const { p, root, emit } = await page({ ...base, devices: [], needsTools: false });
    // the phone was there when the button was pressed
    p.status = { ...base, devices: [phone], needsTools: false };
    await p.install();
    emit("android-event", { v: 1, ev: "error", code: "android_no_device", step: "install", text: "No device found." });
    emit("android-event", { v: 1, ev: "done", ok: false, exit: 1 });
    emit("android-exit", { code: 1, sawDone: true });
    await new Promise((r) => setTimeout(r, 5));
    expect(root.dataset.screen).toBe("waiting");
    expect(text(root)).toContain("The phone was not found");
    p.hide();
  });

  it("the other-PC app error offers to replace it, after a warning", async () => {
    const { p, root, emit, confirms, calls } = await page({ ...base, devices: [phone], needsTools: false });
    await p.install();
    emit("android-event", { v: 1, ev: "error", code: "android_other_key", step: "install", text: "x" });
    emit("android-event", { v: 1, ev: "done", ok: false, exit: 1 });
    emit("android-exit", { code: 1, sawDone: true });
    await new Promise((r) => setTimeout(r, 0));
    root.querySelector<HTMLButtonElement>(".android-replace")!.click();
    await new Promise((r) => setTimeout(r, 0));
    expect(confirms[confirms.length - 1]).toContain("deletes its game files and its saves");
    const starts = calls.filter((c) => c.cmd === "setup_start");
    expect((starts[1].args!.req as { args: string[] }).args).toContain("--replace-app");
    p.hide();
  });

  it("speaks Portuguese", async () => {
    setLang("pt-BR");
    const { root } = await page({ ...base, devices: [phone] });
    expect(text(root)).toContain("Instalar no meu celular");
  });
});
