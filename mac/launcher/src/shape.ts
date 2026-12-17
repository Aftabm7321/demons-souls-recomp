/** "4:3", "16:9" or "16:10" for a WxH size, so the window size list tells each picture's shape (it mixes 4:3 and 16:9). */
export function shapeLabel(size: string): string {
  const [w, h] = size.split("x").map(Number);
  if (!(w > 0 && h > 0)) return "";
  const a = w / h;
  for (const [name, r] of [["4:3", 4 / 3], ["16:9", 16 / 9], ["16:10", 16 / 10]] as const) if (Math.abs(a - r) < 0.01) return name;
  return "";
}

/** The window size list's text: "1280 × 960 (4:3)"; the default entry is 1280 × 720, 16:9. */
export function sizeOptionText(size: string, defaultText: string): string {
  const shape = shapeLabel(size || "1280x720");
  const base = size ? size.replace("x", " × ") : defaultText;
  return shape ? `${base} (${shape})` : base;
}
