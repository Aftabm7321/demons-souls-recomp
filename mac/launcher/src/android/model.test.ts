import { describe, expect, it } from "vitest";
import { initial, reduce } from "../setup/model";
import { AndroidStatus, chosenDevice, installArgs, isDeviceCode, needsConsent, percent, screenFor } from "./model";

const status = (o: Partial<AndroidStatus> = {}): AndroidStatus => ({ supported: true, kit: true, kitReady: true, adb: "adb.exe", devices: [], apkBuilt: false, needsTools: true, ...o });
const dev = (state: string, serial = "A1", model = "Pixel") => ({ serial, state, model });
const ev = (e: Record<string, unknown>) => ({ kind: "event" as const, ev: { v: 1, ...e }, now: 1 });

describe("the Android page's screens", () => {
  it("needs the game's setup before anything", () => {
    expect(screenFor(status({ kitReady: false, devices: [dev("device")] }), null, false)).toBe("notready");
    expect(screenFor(null, null, false)).toBe("notready");
    expect(screenFor(status({ supported: false }), null, false)).toBe("unsupported");
  });

  it("goes from the cable to the permission to the button", () => {
    expect(screenFor(status(), null, false)).toBe("waiting");
    expect(screenFor(status({ adb: null }), null, false)).toBe("waiting");
    expect(screenFor(status({ devices: [dev("offline")] }), null, false)).toBe("waiting");
    expect(screenFor(status({ devices: [dev("unauthorized")] }), null, false)).toBe("unauthorized");
    expect(screenFor(status({ devices: [dev("device")] }), null, false)).toBe("ready");
    // one usable device is enough, whatever else is on the cable
    expect(screenFor(status({ devices: [dev("unauthorized", "B"), dev("device")] }), null, false)).toBe("ready");
  });

  it("follows the run: running, done, error", () => {
    let r = initial("android", 0);
    const s = status({ devices: [dev("device")] });
    expect(screenFor(s, r, false)).toBe("running");
    r = reduce(r, ev({ ev: "done", ok: true, exit: 0 }));
    expect(screenFor(s, r, true)).toBe("done");
    expect(screenFor(s, r, false)).toBe("ready");
    let f = reduce(initial("android", 0), ev({ ev: "error", code: "build_failed", step: "build", text: "x" }));
    f = reduce(f, ev({ ev: "done", ok: false, exit: 1 }));
    expect(screenFor(s, f, false)).toBe("error");
  });

  it("sends a missing phone back to the cable screen, not to an error", () => {
    let f = reduce(initial("android", 0), ev({ ev: "error", code: "android_no_device", step: "install", text: "x" }));
    f = reduce(f, ev({ ev: "done", ok: false, exit: 1 }));
    expect(isDeviceCode(f.error?.code)).toBe(true);
    expect(screenFor(status(), f, false)).toBe("waiting");
    expect(screenFor(status({ devices: [dev("device")] }), f, false)).toBe("ready");
  });

  it("a cancelled run is not an error", () => {
    let f = reduce(initial("android", 0), ev({ ev: "error", code: "cancelled", text: "Stopped" }));
    f = reduce(f, ev({ ev: "done", ok: false, exit: 2 }));
    expect(screenFor(status({ devices: [dev("device")] }), f, false)).toBe("ready");
  });
});

describe("what the install sends", () => {
  it("asks for consent only while the tools are missing", () => {
    expect(needsConsent(status({ needsTools: true }))).toBe(true);
    expect(needsConsent(status({ needsTools: false }))).toBe(false);
    expect(needsConsent(null)).toBe(false);
  });

  it("builds the arguments", () => {
    expect(installArgs({ accept: false, serial: null, replace: false })).toEqual([]);
    expect(installArgs({ accept: true, serial: "A1", replace: true })).toEqual(["--accept-android-licence", "--serial", "A1", "--replace-app"]);
  });

  it("picks the chosen device while it is there, else the first usable one", () => {
    const s = status({ devices: [dev("unauthorized", "U"), dev("device", "A"), dev("device", "B")] });
    expect(chosenDevice(s, "B")?.serial).toBe("B");
    expect(chosenDevice(s, "gone")?.serial).toBe("A");
    expect(chosenDevice(status(), null)).toBeNull();
  });

  it("clamps the percent", () => {
    expect([percent(-1), percent(0.456), percent(2)]).toEqual([0, 45, 100]);
  });
});
