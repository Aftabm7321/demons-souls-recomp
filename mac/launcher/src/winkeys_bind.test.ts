// @vitest-environment happy-dom
// A mouse button bound to a listening slot is not also a click on what is under the pointer.
import { describe, expect, it, vi } from "vitest";

const invoke = vi.fn(async () => ({ actions: [["attack", ["LMB", ""]]], byLetter: false, moved: null, editable: true }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

describe("binding a mouse button", () => {
  it("swallows the click that follows, and only that one", async () => {
    document.body.innerHTML = `<div id="win-keys"></div><p id="win-keys-msg"></p><button id="win-keys-reset"></button><button id="other"></button>`;
    const { initWinKeys, renderWinKeys } = await import("./winkeys");
    initWinKeys();
    await renderWinKeys();
    const other = document.getElementById("other")!;
    const clicked = vi.fn();
    other.addEventListener("click", clicked);
    const mouse = (type: string, button: number) => other.dispatchEvent(new MouseEvent(type, { button, detail: 1, bubbles: true, cancelable: true }));
    const listen = () => document.querySelector<HTMLButtonElement>(".bind")!.click();

    listen();
    mouse("mousedown", 0);
    mouse("click", 0);
    expect(invoke).toHaveBeenCalledWith("win_set_key", { action: "attack", slot: 0, key: "LMB" });
    expect(clicked).not.toHaveBeenCalled();
    mouse("mousedown", 0);
    mouse("click", 0);
    expect(clicked).toHaveBeenCalledTimes(1);

    await new Promise((r) => setTimeout(r, 600));
    listen();
    mouse("mousedown", 2); // no click comes of it
    other.click(); // from the keyboard
    expect(clicked).toHaveBeenCalledTimes(2);
  });
});
