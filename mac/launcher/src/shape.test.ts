import { describe, expect, it } from "vitest";
import { shapeLabel, sizeOptionText } from "./shape";

describe("the window size list says each picture's shape", () => {
  it("labels 4:3, 16:9 and 16:10 sizes", () => {
    for (const s of ["640x480", "800x600", "960x720", "1024x768", "1280x960", "1440x1080"]) expect(shapeLabel(s), s).toBe("4:3");
    for (const s of ["1600x900", "1920x1080", "2560x1440", "3840x2160"]) expect(shapeLabel(s), s).toBe("16:9");
    expect(shapeLabel("1280x800")).toBe("16:10");
    expect(shapeLabel("")).toBe("");
    expect(shapeLabel("nonsense")).toBe("");
  });
  it("puts it after the size", () => {
    expect(sizeOptionText("1440x1080", "x")).toBe("1440 × 1080 (4:3)");
    expect(sizeOptionText("", "1280 × 720 (default)")).toBe("1280 × 720 (default) (16:9)");
  });
});
