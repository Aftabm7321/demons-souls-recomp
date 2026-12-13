// The Credits page (GitHub #67): docs/CREDITS.md of the port folder, read each time the page opens, so new names
// need no rebuild. The same small Markdown as the Windows and Linux launchers read: "# " (the title) left out,
// "## " a section, "- " a bullet, other lines continue the block above (the file is wrapped at ~115 columns),
// **bold** and [text](link) (shown as its text). Web addresses in the text open in the browser.
import { invoke } from "@tauri-apps/api/core";
import { t } from "./i18n";

type Block = { kind: "p" | "li" | "h"; text: string };

export function mdBlocks(md: string): Block[] {
  const blocks: Block[] = [];
  let open = false;
  for (const ln of md.split(/\r?\n/)) {
    const s = ln.trim();
    if (!s || ln.startsWith("# ")) open = false;
    else if (ln.startsWith("## ")) { blocks.push({ kind: "h", text: s.slice(3) }); open = false; }
    else if (ln.startsWith("- ")) { blocks.push({ kind: "li", text: s.slice(2) }); open = true; }
    else if (open) blocks[blocks.length - 1].text += " " + s;
    else { blocks.push({ kind: "p", text: s }); open = true; }
  }
  return blocks;
}

function inline(el: HTMLElement, text: string) {
  text = text.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
  text.split("**").forEach((part, i) => {
    if (!part) return;
    const into = i % 2 ? el.appendChild(document.createElement("strong")) : el;
    let pos = 0;
    for (const m of part.matchAll(/https?:\/\/\S+/g)) {
      into.append(part.slice(pos, m.index));
      const a = document.createElement("a");
      a.href = "#";
      a.textContent = m[0];
      a.addEventListener("click", (e) => { e.preventDefault(); invoke("open_url", { url: m[0] }).catch(() => {}); });
      into.append(a);
      pos = (m.index ?? 0) + m[0].length;
    }
    into.append(part.slice(pos));
  });
}

export async function showCredits() {
  const box = document.getElementById("credits-body");
  if (!box) return;
  const md = await invoke<string>("read_credits").catch(() => "");
  box.replaceChildren();
  if (!md.trim()) {
    const p = box.appendChild(document.createElement("p"));
    p.className = "hint";
    p.textContent = t("credits.missing");
    return;
  }
  let section: HTMLElement = box;
  let list: HTMLUListElement | null = null;
  for (const b of mdBlocks(md)) {
    if (b.kind === "h") {
      section = box.appendChild(document.createElement("section"));
      section.className = "section";
      inline(section.appendChild(document.createElement("h2")), b.text);
      list = null;
    } else if (b.kind === "li") {
      if (!list) list = section.appendChild(document.createElement("ul"));
      inline(list.appendChild(document.createElement("li")), b.text);
    } else {
      inline(section.appendChild(document.createElement("p")), b.text);
      list = null;
    }
  }
}
