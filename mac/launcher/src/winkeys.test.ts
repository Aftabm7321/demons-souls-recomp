import { describe, expect, it } from "vitest";
import cpp from "../../../project/launcher/launcher.cpp?raw";
import { MOUSE, keyNameOf } from "./winkeys";

const ev = (code: string, keyCode: number) => ({ code, keyCode });

describe("the Controls page's key names (launcher.cpp key_name_of_vk)", () => {
  it("are all the classic's KEYDEFS names", () => {
    const table = cpp.slice(cpp.indexOf("static const KeyDef KEYDEFS[]"));
    const names = new Set(Array.from(table.slice(0, table.indexOf("};")).matchAll(/\{L"(\w+)"/g), (m) => m[1]));
    const made = new Set<string>(MOUSE);
    for (let vk = 8; vk < 256; vk++) for (const code of ["", "ShiftRight", "ControlRight", "AltRight"]) {
      const n = keyNameOf(ev(code, vk), true);
      if (n && n.length > 1) made.add(n);
    }
    expect([...made].filter((n) => !names.has(n))).toEqual([]);
    expect([...names].filter((n) => !made.has(n))).toEqual(["F7"]); // Easy mode's key
  });

  it("stores letters by their place unless keys by letter", () => {
    expect(keyNameOf(ev("KeyW", 90), false)).toBe("W"); // AZERTY's Z, where US has W
    expect(keyNameOf(ev("KeyW", 90), true)).toBe("Z");
    expect(keyNameOf(ev("Semicolon", 77), false)).toBe("M"); // no US letter at that place
    expect(keyNameOf(ev("KeyM", 188), false)).toBe("COMMA"); // AZERTY's comma
  });

  it("refuses the game's own keys and skips unknown ones", () => {
    for (const vk of [112, 118, 119, 120, 122, 123, 91]) expect(keyNameOf(ev("", vk), false)).toBeNull();
    expect(keyNameOf(ev("Pause", 19), false)).toBe("");
    expect(keyNameOf(ev("Numpad3", 99), false)).toBe("NUM3");
    expect(keyNameOf(ev("Digit3", 51), false)).toBe("3");
  });
});
