// The Android page's state machine (Windows launcher): pure functions from what the launcher knows (android_status:
// the setup, adb and the devices) and the run of `run.py android` (the setup model's RunState) to the screen to show.
// Nothing here touches the DOM or Tauri, so every state is tested with plain objects (model.test.ts).
import { RunState } from "../setup/model";

export interface Device {
  serial: string;
  state: string;
  model: string;
}

export interface AndroidStatus {
  supported: boolean;
  kit: boolean;
  kitReady: boolean;
  adb: string | null;
  devices: Device[];
  apkBuilt: boolean;
  needsTools: boolean;
}

export type Screen = "unsupported" | "notready" | "waiting" | "unauthorized" | "ready" | "running" | "done" | "error";

/** Errors that only mean "the phone is not there (yet)": the app is built, the page goes back to the cable screen. */
export const DEVICE_CODES = ["android_no_device", "android_unauthorized", "android_device_state", "android_several"] as const;

export const isDeviceCode = (c: string | undefined | null): boolean => !!c && (DEVICE_CODES as readonly string[]).includes(c);

/** Devices adb lists as usable (authorised and online). */
export const readyDevices = (s: AndroidStatus | null): Device[] => (s?.devices ?? []).filter((d) => d.state === "device");

/** The device to install on: the one picked in the list when it is still connected, else the only (or first) one. */
export function chosenDevice(s: AndroidStatus | null, serial: string | null): Device | null {
  const r = readyDevices(s);
  return r.find((d) => d.serial === serial) ?? r[0] ?? null;
}

/** What the page shows. `finished`: the player has not left the "done" screen yet. */
export function screenFor(s: AndroidStatus | null, run: RunState | null, finished: boolean): Screen {
  if (s && !s.supported) return "unsupported";
  if (run?.phase === "running") return "running";
  if (run?.phase === "done" && finished) return "done";
  if ((run?.phase === "failed" || run?.phase === "crashed") && !isDeviceCode(run.error?.code) && !finished) return "error";
  if (!s || !s.kit || !s.kitReady) return "notready";
  if (readyDevices(s).length) return "ready";
  if (s.devices.some((d) => d.state === "unauthorized" || d.state === "authorizing")) return "unauthorized";
  return "waiting";
}

/** The first install downloads the tools and accepts Google's licence: that needs the player's yes. */
export const needsConsent = (s: AndroidStatus | null): boolean => !!s?.needsTools;

export interface InstallChoice {
  accept: boolean;
  serial: string | null;
  replace: boolean;
}

/** The arguments of `run.py android` (the launcher checks them again: setup.rs check_args). */
export function installArgs(c: InstallChoice): string[] {
  const a: string[] = [];
  if (c.accept) a.push("--accept-android-licence");
  if (c.serial) a.push("--serial", c.serial);
  if (c.replace) a.push("--replace-app");
  return a;
}

/** Whole percent of the run, 0..100, for the bar: the plan's weights and each step's own progress. */
export function percent(fraction: number): number {
  return Math.max(0, Math.min(100, Math.floor(fraction * 100)));
}
