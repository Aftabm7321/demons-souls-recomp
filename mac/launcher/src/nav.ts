// Where a page name leads. The launcher is one open page (Play: the everyday settings, the rarer ones
// in folded sections under them) plus Saves & trophies, Controls, Updates and Credits. The names of
// the older pages (Graphics, Performance, Game, Advanced and its tabs) still work: `--view`,
// `data-go` and the docs' screenshots use them, and they land on the page and section that now
// holds what they had.

/** The page, the folded section to open there, and the element to scroll to. */
export interface Target {
  view: string;
  open?: string;
  anchor?: string;
}

/** The pages (`#view-<name>`) a name can lead to. The Windows Setup view is shown by setup/wire.ts
 *  alone. */
export const VIEWS = ["home", "saves", "controls", "android", "updates", "credits"];

const INSTALL: Target = { view: "updates", anchor: "upd-install" };

const ALIASES: Record<string, Target> = {
  play: { view: "home" },
  graphics: { view: "home", anchor: "sec-picture" },
  performance: { view: "home", anchor: "sec-picture" },
  game: { view: "home", anchor: "sec-world" },
  "game:saves": { view: "saves" },
  "game:trophies": { view: "saves", anchor: "trophy-list" },
  advanced: INSTALL,
  "advanced:install": INSTALL,
  "updates:install": INSTALL,
  "advanced:updates": { view: "updates" },
  "advanced:log": { view: "home", open: "more-trouble", anchor: "trouble-log" },
  "advanced:diagnostics": { view: "home", open: "more-trouble", anchor: "report-card" },
  "advanced:env": { view: "home", open: "more-trouble", anchor: "trouble-env" },
};

/** `page` or `page:section`; null for a name that leads nowhere. */
export function resolveGo(name: string): Target | null {
  const n = (name ?? "").trim();
  if (!n) return null;
  if (ALIASES[n]) return ALIASES[n];
  const [page, sub] = n.split(":");
  if (page.startsWith("more-")) return { view: "home", open: page };
  if (!VIEWS.includes(page)) return ALIASES[page] ?? null; // an old page with a tab it never had
  if (page === "home" && sub) return sub.startsWith("more-") ? { view: "home", open: sub } : { view: "home", anchor: sub };
  return { view: page };
}

/** The folded sections that are open (settings.uiOpen) after one opens or closes. */
export function withOpen(list: readonly string[], id: string, open: boolean): string[] {
  const rest = list.filter((x) => x !== id);
  return open ? [...rest, id] : rest;
}
