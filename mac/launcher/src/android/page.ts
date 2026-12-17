// The Android page (Windows): one button that installs the game on a phone or handheld. It polls the launcher for the
// cable (android_status), asks once before the first download, and runs `run.py android` through setup_start; the
// run's events come as android-event / android-line / android-exit (setup.rs), so the Setup view never sees them.
import { Key, STRINGS, t } from "../i18n";
import { Api } from "../setup/controller";
import { RunState, StepRow, fraction, initial, reduce, stepFraction } from "../setup/model";
import { button, el, errorWords } from "../setup/view";
import { AndroidStatus, Screen, chosenDevice, installArgs, isDeviceCode, needsConsent, percent, readyDevices, screenFor } from "./model";

const POLL_MS = 2500;
const STEP_ICON: Record<StepRow["state"], string> = { todo: "○", running: "◐", done: "✓", skip: "✓", fail: "✕" };

const has = (k: string): k is Key => k in STRINGS.en;

export class AndroidPage {
  status: AndroidStatus | null = null;
  run: RunState | null = null;
  /** The device list's pick (serial). */
  serial: string | null = null;
  /** The run ended well and the player has not left the screen. */
  finished = false;
  /** A line above the cable screen: why the run came back to it. */
  notice = "";
  private timer = 0;
  private visible = false;
  private accepted = false;
  private replaced = false;
  private starting = false;
  private polling = false;

  constructor(readonly api: Api, readonly root: HTMLElement) {}

  async init() {
    await this.api.listen<Record<string, unknown>>("android-event", (ev) => this.feed({ kind: "event", ev, now: this.api.now() }));
    await this.api.listen<string>("android-line", (text) => this.feed({ kind: "line", text, now: this.api.now() }));
    await this.api.listen<{ code: number; sawDone: boolean }>("android-exit", (x) => {
      this.feed({ kind: "exit", code: x.code, sawDone: x.sawDone, now: this.api.now() });
      void this.ended();
    });
  }

  private feed(x: Parameters<typeof reduce>[1]) {
    if (!this.run) return;
    this.run = reduce(this.run, x);
    this.render();
  }

  show() {
    this.visible = true;
    void this.refresh();
  }

  hide() {
    this.visible = false;
    window.clearTimeout(this.timer);
    this.timer = 0;
  }

  /** Read the cable, again in a moment while the page is open and nothing runs. */
  async refresh() {
    if (this.polling) return;
    this.polling = true;
    try {
      this.status = await this.api.invoke<AndroidStatus>("android_status");
    } catch {
      this.status = null;
    } finally {
      this.polling = false;
    }
    this.render();
    window.clearTimeout(this.timer);
    this.timer = 0;
    if (this.visible && this.run?.phase !== "running") this.timer = window.setTimeout(() => void this.refresh(), POLL_MS);
  }

  get screen(): Screen {
    return screenFor(this.status, this.run, this.finished);
  }

  // ---- actions --------------------------------------------------------------------------------

  /** The one button. The first time it asks once: what is downloaded and Google's licence. */
  async install(replace = false) {
    if (this.starting || this.run?.phase === "running") return;
    const dev = chosenDevice(this.status, this.serial);
    if (!dev) return;
    if (replace) {
      if (!(await this.api.confirm(t("android.replaceAsk"), t("android.replaceGo"), t("android.cancel")))) return;
      this.replaced = true;
    } else {
      this.replaced = false;
    }
    if (needsConsent(this.status) && !this.accepted) {
      if (!(await this.api.confirm(t("android.consent"), t("android.consentGo"), t("android.cancel")))) return;
      this.accepted = true;
    }
    await this.start(dev.serial);
  }

  private async start(serial: string) {
    this.starting = true;
    this.serial = serial;
    this.notice = "";
    this.finished = false;
    this.run = initial("android", this.api.now());
    this.render();
    try {
      await this.api.invoke("setup_start", { req: { op: "android", args: installArgs({ accept: this.accepted, serial, replace: this.replaced }), lowPriority: false } });
    } catch (e) {
      // refused before anything started: another run of the launcher has the folder
      const msg = String(e);
      const busy = msg.startsWith("busy");
      this.feed({ kind: "event", ev: { v: 1, ev: "error", code: busy ? "android_busy" : "internal", text: msg }, now: this.api.now() });
      this.feed({ kind: "event", ev: { v: 1, ev: "done", ok: false, exit: 1 }, now: this.api.now() });
      this.feed({ kind: "exit", code: 1, sawDone: true, now: this.api.now() });
    } finally {
      this.starting = false;
    }
  }

  private async ended() {
    const r = this.run;
    if (!r) return;
    this.finished = r.phase === "done";
    const code = r.error?.code;
    if (code === "licence_needed" && !this.accepted) {
      // the page thought the tools were there; the script says they are not: ask now, once
      if (await this.api.confirm(t("android.consent"), t("android.consentGo"), t("android.cancel"))) {
        this.accepted = true;
        const dev = chosenDevice(this.status, this.serial);
        if (dev) return void (await this.start(dev.serial));
      }
      this.run = null;
    } else if (isDeviceCode(code)) {
      this.notice = code!;
    } else if (r.phase === "cancelled") {
      this.run = null;
      this.notice = "cancelled";
    }
    await this.refresh();
  }

  async cancel() {
    await this.api.invoke("setup_cancel").catch(() => undefined);
  }

  dismiss() {
    this.finished = false;
    this.run = null;
    this.notice = "";
    void this.refresh();
  }

  async copyReport() {
    const e = this.run?.error;
    const md = await this.api.invoke<string>("setup_report", {
      input: { op: "android", kit: String(this.run?.hello?.kit ?? ""), region: "", step: e?.step ?? "", code: e?.code ?? "", text: e?.text ?? "", image: "", lines: this.run?.log.tail(60) ?? [] },
    });
    await this.api.copy(md);
    this.copied = true;
    this.render();
  }
  private copied = false;

  // ---- rendering ------------------------------------------------------------------------------

  render() {
    const s = this.screen;
    this.root.dataset.screen = s;
    const box = el("div", `android-box android-${s}`);
    switch (s) {
      case "unsupported":
      case "notready":
        box.append(el("h2", "", t("android.notReadyTitle")), el("p", "", t("android.notReady")));
        break;
      case "waiting":
        this.renderWaiting(box, false);
        break;
      case "unauthorized":
        this.renderWaiting(box, true);
        break;
      case "ready":
        this.renderReady(box);
        break;
      case "running":
        this.renderRunning(box);
        break;
      case "done":
        this.renderDone(box);
        break;
      case "error":
        this.renderError(box);
        break;
    }
    // keep a step list the player is reading open across renders (details)
    const open = this.root.querySelector<HTMLDetailsElement>("details.android-usb")?.open;
    this.root.replaceChildren(box);
    if (open) box.querySelector<HTMLDetailsElement>("details.android-usb")?.setAttribute("open", "");
  }

  private noticeLine(box: HTMLElement) {
    if (!this.notice) return;
    const k = `android.err.${this.notice}`;
    const text = this.notice === "cancelled" ? t("android.cancelled") : has(k) ? t(k, {}) : this.notice;
    const todo = has(`${k}.do`) ? ". " + t(`${k}.do` as Key, {}) : "";
    box.append(el("p", "banner android-notice", text + todo));
  }

  private usbSteps(): HTMLElement {
    const d = el("details", "android-usb");
    d.append(el("summary", "", t("android.usbTitle")));
    const ol = el("ol", "android-usb-steps");
    for (const k of ["android.usb1", "android.usb2", "android.usb3", "android.usb4"] as Key[]) ol.append(el("li", "", t(k)));
    d.append(ol);
    return d;
  }

  private renderWaiting(box: HTMLElement, unauthorized: boolean) {
    this.noticeLine(box);
    box.append(el("h2", "android-head", t(unauthorized ? "android.allowTitle" : "android.waitTitle")));
    box.append(el("p", "android-lead", t(unauthorized ? "android.allow" : "android.wait")));
    box.append(this.waitingBar());
    if (!unauthorized) box.append(el("p", "small muted", t("android.waitHelp")));
    box.append(this.usbSteps());
    const dev = this.status?.devices.find((d) => d.state !== "device");
    if (dev && !unauthorized) box.append(el("p", "small muted", t("android.seen", { model: dev.model, state: dev.state })));
  }

  private waitingBar(): HTMLElement {
    const bar = el("div", "progress android-wait");
    bar.append(el("div"));
    return bar;
  }

  private renderReady(box: HTMLElement) {
    this.noticeLine(box);
    const devs = readyDevices(this.status);
    const dev = chosenDevice(this.status, this.serial)!;
    box.append(el("h2", "android-head android-device", t("android.connected", { model: dev.model })));
    if (devs.length > 1) {
      const row = el("div", "row");
      row.append(el("label", "small", t("android.pick")));
      const sel = el("select", "android-pick");
      for (const d of devs) {
        const o = el("option", "", `${d.model} (${d.serial})`);
        o.value = d.serial;
        o.selected = d.serial === dev.serial;
        sel.append(o);
      }
      sel.addEventListener("change", () => {
        this.serial = sel.value;
        this.render();
      });
      row.append(sel);
      box.append(row);
    }
    const built = !!this.status?.apkBuilt;
    box.append(el("p", "android-lead", t(built ? "android.readyBuilt" : "android.ready")));
    const acts = el("div", "row actions");
    acts.append(button(t("android.install"), "primary big android-install", () => void this.install()));
    box.append(acts);
    if (this.status?.needsTools) box.append(el("p", "small muted android-first", t("android.first")));
    if (!built) box.append(el("p", "small muted android-time", t("android.time")));
  }

  private stepTitle(r: StepRow): string {
    const k = `android.step.${r.id}`;
    return has(k) ? t(k) : r.title;
  }

  private renderRunning(box: HTMLElement) {
    const run = this.run!;
    const dev = chosenDevice(this.status, this.serial);
    box.append(el("h2", "android-head", t("android.running", { model: dev?.model ?? "" })));
    const pct = percent(fraction(run));
    const top = el("div", "row android-top");
    top.append(el("span", "grow small muted", t("android.keep")), el("span", "android-pct", `${pct}%`));
    const bar = el("div", "progress android-bar");
    const fill = el("div");
    fill.style.width = `${pct}%`;
    bar.append(fill);
    box.append(top, bar, this.stepsList(run));
    const acts = el("div", "row actions");
    acts.append(button(t("android.stop"), "danger android-cancel", () => void this.cancel()));
    box.append(acts, this.logBox());
  }

  private stepsList(run: RunState): HTMLElement {
    const ul = el("ul", "setup-steps android-steps");
    for (const r of run.steps) {
      if (r.id === "bash" && (r.state === "skip" || r.state === "done") && r.started === undefined) continue; // already there: not worth a row
      const li = el("li", `setup-step state-${r.state}`);
      li.dataset.step = r.id;
      const head = el("div", "row setup-step-head");
      head.append(el("span", "setup-step-icon", STEP_ICON[r.state]), el("span", "grow setup-step-name", this.stepTitle(r)));
      if (r.state === "running" && (r.total || r.download)) head.append(el("span", "small muted", `${Math.floor(stepFraction(r) * 100)}%`));
      li.append(head);
      ul.append(li);
    }
    return ul;
  }

  private logBox(): HTMLElement {
    const det = el("details", "setup-log android-log");
    det.append(el("summary", "", t("android.log")));
    det.append(el("pre", "setup-log-text", (this.run?.log.tail(300) ?? []).join("\n")));
    return det;
  }

  private renderDone(box: HTMLElement) {
    const dev = chosenDevice(this.status, this.serial);
    box.append(el("h2", "android-head android-done-title", t("android.doneTitle", { model: dev?.model ?? "" })));
    box.append(el("p", "android-lead", t("android.done")), el("p", "small muted", t("android.doneUpdate")));
    for (const m of this.run?.msgs.filter((x) => x.level === "warn") ?? []) box.append(el("p", "small warn-text", m.text));
    const acts = el("div", "row actions");
    acts.append(button(t("android.ok"), "primary big android-ok", () => this.dismiss()));
    box.append(acts);
  }

  private renderError(box: HTMLElement) {
    const e = this.run!.error ?? { code: "internal", step: null, text: "", hint: null, extra: {} };
    const k = `android.err.${e.code}`;
    const wrap = el("div", "banner setup-error");
    wrap.dataset.code = e.code;
    if (has(k)) {
      wrap.append(el("strong", "setup-error-title", t(k)));
      if (has(`${k}.do`)) wrap.append(el("p", "setup-error-todo", t(`${k}.do` as Key)));
      if (e.text && e.text !== t(k)) wrap.append(el("p", "small muted setup-error-text", e.text));
    } else {
      const w = errorWords(e);
      wrap.append(el("strong", "setup-error-title", w.title));
      if (w.todo) wrap.append(el("p", "setup-error-todo", w.todo));
      if (e.text && e.text !== w.title && e.text !== w.todo) wrap.append(el("p", "small muted setup-error-text", e.text));
    }
    box.append(wrap);
    const acts = el("div", "row actions");
    if (e.code === "android_other_key") acts.append(button(t("android.replaceGo"), "primary big android-replace", () => void this.install(true)));
    else acts.append(button(t("android.tryAgain"), "primary big android-again", () => void this.retry()));
    acts.append(button(this.copied ? t("android.copied") : t("android.copyReport"), "link android-copy-report", () => void this.copyReport()));
    box.append(acts, this.logBox());
  }

  private async retry() {
    this.run = null;
    this.copied = false;
    await this.refresh();
    if (this.screen === "ready") await this.install();
  }
}
