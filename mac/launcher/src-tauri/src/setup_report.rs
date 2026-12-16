//! The setup's "Copy report" and "Save report…" (gui_design.md 3.5): a Markdown block with the OS,
//! the kit's and the launcher's versions, region, step, code, free space and the last 60 log lines;
//! and a .zip with it, the setup log and setup_events.jsonl. Everything is redacted first:
//! the install folder becomes `<install>`, the disc image `<image>`, the home folder `<home>`, and the
//! user name is replaced wherever it appears (also as an 8.3 short name such as `JOHNSM~1`). A
//! 32-hex-digit token (the shape of a disc key) becomes `<key?>`. Nothing is sent anywhere.

use serde::Deserialize;
use std::path::{Path, PathBuf};

/// What gets replaced, longest first.
pub struct Redactor {
    pairs: Vec<(String, String)>,
    /// The 8.3 short form's first 6 letters (`JOHNSM` for JohnSmith), upper-case.
    short6: Option<String>,
    user: Option<String>,
}

fn variants(p: &str) -> Vec<String> {
    let p = p.trim_end_matches(['\\', '/']);
    if p.is_empty() {
        return Vec::new();
    }
    let mut v = vec![p.to_string(), p.replace('\\', "/"), p.replace('/', "\\"), p.replace('\\', "\\\\")];
    v.sort();
    v.dedup();
    v
}

/// `text` with every ASCII-case-insensitive match of `needle` replaced.
fn replace_ci(text: &str, needle: &str, with: &str) -> String {
    if needle.is_empty() {
        return text.to_string();
    }
    let (lt, ln) = (text.to_ascii_lowercase(), needle.to_ascii_lowercase());
    let mut out = String::with_capacity(text.len());
    let mut i = 0;
    while let Some(k) = lt[i..].find(&ln) {
        // to_ascii_lowercase keeps every byte offset, and a UTF-8 needle can only match at char
        // boundaries (a lead byte is never a continuation byte)
        let at = i + k;
        out.push_str(&text[i..at]);
        out.push_str(with);
        i = at + ln.len();
    }
    out.push_str(&text[i..]);
    out
}

impl Redactor {
    pub fn new(install: Option<&Path>, image: Option<&Path>, home: Option<&Path>, user: Option<&str>, short_home: Option<&str>) -> Redactor {
        let mut pairs: Vec<(String, String)> = Vec::new();
        for (p, tag) in [(install, "<install>"), (image, "<image>"), (home, "<home>")] {
            if let Some(p) = p {
                for v in variants(&p.to_string_lossy()) {
                    pairs.push((v, tag.into()));
                }
            }
        }
        if let Some(s) = short_home {
            for v in variants(s) {
                pairs.push((v, "<home>".into()));
            }
        }
        // longest first: the install folder may be inside the home folder
        pairs.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
        let user = user.map(str::trim).filter(|u| u.len() >= 2).map(String::from);
        let short6 = user.as_ref().map(|u| u.chars().filter(|c| c.is_ascii_alphanumeric()).take(6).collect::<String>().to_ascii_uppercase()).filter(|s| s.len() >= 2);
        Redactor { pairs, short6, user }
    }

    pub fn apply(&self, text: &str) -> String {
        let mut t = text.to_string();
        for (from, to) in &self.pairs {
            t = replace_ci(&t, from, to);
        }
        if let Some(s6) = &self.short6 {
            t = replace_short_names(&t, s6);
        }
        if let Some(u) = &self.user {
            t = replace_ci(&t, u, "<user>");
        }
        hide_keys(&t)
    }
}

/// `JOHNSM~1` (any digit count) -> `<user>`.
fn replace_short_names(t: &str, s6: &str) -> String {
    let pat = format!("{s6}~");
    let lt = t.to_ascii_uppercase();
    let mut out = String::new();
    let mut i = 0;
    while let Some(k) = lt[i..].find(&pat) {
        let at = i + k;
        let mut end = at + pat.len();
        let digits = lt[end..].bytes().take_while(u8::is_ascii_digit).count();
        if digits == 0 || !t.is_char_boundary(at) {
            out.push_str(&t[i..end]);
            i = end;
            continue;
        }
        end += digits;
        out.push_str(&t[i..at]);
        out.push_str("<user>");
        i = end;
    }
    out.push_str(&t[i..]);
    out
}

/// Exactly 32 hex digits between non-hex characters: the shape of a disc key.
fn hide_keys(t: &str) -> String {
    let b = t.as_bytes();
    let mut out = String::with_capacity(t.len());
    let mut i = 0;
    let mut last = 0;
    while i < b.len() {
        if b[i].is_ascii_hexdigit() && (i == 0 || !b[i - 1].is_ascii_alphanumeric()) {
            let n = b[i..].iter().take_while(|c| c.is_ascii_hexdigit()).count();
            let after = b.get(i + n);
            if n == 32 && after.is_none_or(|c| !c.is_ascii_alphanumeric()) {
                out.push_str(&t[last..i]);
                out.push_str("<key?>");
                i += n;
                last = i;
                continue;
            }
            i += n.max(1);
            continue;
        }
        i += 1;
    }
    out.push_str(&t[last..]);
    out
}

#[derive(Deserialize, Default, Debug)]
#[serde(rename_all = "camelCase", default)]
pub struct ReportInput {
    pub op: String,
    pub kit: String,
    pub region: String,
    pub step: String,
    pub code: String,
    pub text: String,
    pub image: String,
    pub lines: Vec<String>,
}

/// The Markdown block.
pub fn markdown(inp: &ReportInput, os: &str, launcher: &str, free: Option<u64>, red: &Redactor) -> String {
    let tail: Vec<&String> = inp.lines.iter().rev().take(60).collect::<Vec<_>>().into_iter().rev().collect();
    let mut s = String::new();
    s.push_str("### Demon's Souls setup report\n\n");
    let row = |s: &mut String, k: &str, v: &str| {
        if !v.trim().is_empty() {
            s.push_str(&format!("- **{k}:** {}\n", v.trim()));
        }
    };
    row(&mut s, "OS", os);
    row(&mut s, "Kit", &inp.kit);
    row(&mut s, "Launcher", launcher);
    row(&mut s, "Op", &inp.op);
    row(&mut s, "Region", &inp.region);
    row(&mut s, "Step", &inp.step);
    row(&mut s, "Code", &inp.code);
    row(&mut s, "Message", &inp.text);
    if let Some(f) = free {
        row(&mut s, "Free space", &format!("{:.1} GB", f as f64 / (1u64 << 30) as f64));
    }
    s.push_str(&format!("\nLast {} log lines:\n\n```\n", tail.len()));
    for l in tail {
        s.push_str(l.trim_end_matches(['\r', '\n']));
        s.push('\n');
    }
    s.push_str("```\n");
    red.apply(&s)
}

/// Windows' name and build ("Windows 10.0.26300"), from the registry; the OS's name elsewhere.
pub fn os_line() -> String {
    use crate::win::{reg_dword, reg_string, Hive};
    const K: &str = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion";
    if cfg!(windows) {
        let name = reg_string(Hive::LocalMachine, K, "ProductName").unwrap_or_else(|| "Windows".into());
        let build = reg_string(Hive::LocalMachine, K, "CurrentBuild").unwrap_or_default();
        let ubr = reg_dword(Hive::LocalMachine, K, "UBR").map(|u| format!(".{u}")).unwrap_or_default();
        // ProductName says "Windows 10" on Windows 11 too; the build tells them apart (22000+ = 11)
        let eleven = build.parse::<u32>().is_ok_and(|b| b >= 22000);
        let name = if eleven { name.replacen("Windows 10", "Windows 11", 1) } else { name };
        format!("{name} (build {build}{ubr})")
    } else {
        std::env::consts::OS.to_string()
    }
}

/// The 8.3 short form of a path (Windows), when it differs.
#[cfg(windows)]
pub fn short_path(p: &Path) -> Option<String> {
    use std::os::windows::ffi::{OsStrExt, OsStringExt};
    use windows_sys::Win32::Storage::FileSystem::GetShortPathNameW;
    let w: Vec<u16> = p.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let mut buf = vec![0u16; 1024];
    let n = unsafe { GetShortPathNameW(w.as_ptr(), buf.as_mut_ptr(), buf.len() as u32) } as usize;
    if n == 0 || n >= buf.len() {
        return None;
    }
    let s = std::ffi::OsString::from_wide(&buf[..n]).to_string_lossy().into_owned();
    (s != p.to_string_lossy()).then_some(s)
}
#[cfg(not(windows))]
pub fn short_path(_p: &Path) -> Option<String> {
    None
}

/// The redactor for this PC.
pub fn redactor(install: Option<&Path>, image: Option<&Path>) -> Redactor {
    let home = crate::platform::home();
    let user = std::env::var("USERNAME").ok().or_else(|| std::env::var("USER").ok()).or_else(|| home.file_name().map(|n| n.to_string_lossy().into_owned()));
    Redactor::new(install, image, Some(&home), user.as_deref(), short_path(&home).as_deref())
}

/// The .zip for "Save report…": report.md, the op's log and setup_events.jsonl (each redacted).
pub fn save_zip(dest: &Path, md: &str, root: &Path, op: &str, red: &Redactor) -> Result<PathBuf, String> {
    let now = crate::now_secs();
    let mut entries = vec![crate::zipfile::Entry { name: "report.md".into(), data: md.as_bytes().to_vec(), mtime: now }];
    let logs = root.join("logs");
    let op = if op.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') { op } else { "install" };
    for name in [format!("setup_{op}.log"), "setup_events.jsonl".to_string(), "setup_state.json".to_string()] {
        if let Ok(b) = std::fs::read(logs.join(&name)) {
            // the last 4 MB of a log is plenty
            let b = &b[b.len().saturating_sub(4 << 20)..];
            entries.push(crate::zipfile::Entry { name, data: red.apply(&String::from_utf8_lossy(b)).into_bytes(), mtime: now });
        }
    }
    crate::zipfile::write(dest, &entries)?;
    Ok(dest.to_path_buf())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn red() -> Redactor {
        Redactor::new(
            Some(Path::new(r"D:\Games\DemonsSouls")),
            Some(Path::new(r"E:\Dumps\Demon's Souls (Europe).zip")),
            Some(Path::new(r"C:\Users\JohnSmith")),
            Some("JohnSmith"),
            Some(r"C:\Users\JOHNSM~1"),
        )
    }

    #[test]
    fn paths_and_the_user_name_are_gone() {
        let r = red();
        let t = r"lift: D:\Games\DemonsSouls\port\x.c; image E:\Dumps\Demon's Souls (Europe).zip
keys at C:\Users\JohnSmith\AppData\Roaming\demons-souls-recomp\keys and c:/users/johnsmith/x
temp C:\Users\JOHNSM~1\AppData\Local\Temp\pip-1, JOHNSM~12 too; johnsmith said hi; json D:\\Games\\DemonsSouls\\game";
        let o = r.apply(t);
        for bad in ["JohnSmith", "johnsmith", "JOHNSM~1", "DemonsSouls\\port", "Dumps", "Games\\\\DemonsSouls"] {
            assert!(!o.contains(bad), "{bad} in {o}");
        }
        assert!(o.contains(r"<install>\port\x.c"));
        assert!(o.contains("image <image>"));
        assert!(o.contains(r"<home>\AppData\Roaming"));
        assert!(o.contains("<home>/x"));
        assert!(o.contains(r"<home>\AppData\Local\Temp"));
        assert!(o.contains("<user> said hi"));
    }

    #[test]
    fn disc_keys_are_hidden_but_hashes_stay() {
        let r = Redactor::new(None, None, None, None, None);
        let key = "00112233445566778899AABBCCDDEEFF";
        let sha = "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5";
        let o = r.apply(&format!("key={key} sha {sha} x{key}"));
        assert!(!o.starts_with(&format!("key={key}")));
        assert!(o.contains("key=<key?>"));
        assert!(o.contains(sha));
        assert!(o.contains(&format!("x{key}")), "inside a word: not a key on its own");
    }

    #[test]
    fn non_ascii_text_survives() {
        let r = Redactor::new(Some(Path::new(r"D:\Jogos Demônio")), None, None, Some("José"), None);
        assert_eq!(r.apply(r"em D:\Jogos Demônio\game, olá José"), r"em <install>\game, olá <user>");
    }

    #[test]
    fn the_markdown_block() {
        let inp = ReportInput {
            op: "install".into(),
            kit: "v1.9.0".into(),
            region: "EU".into(),
            step: "lift".into(),
            code: "lift_failed".into(),
            text: r"see D:\Games\DemonsSouls\logs\lift.log".into(),
            image: String::new(),
            lines: (0..100).map(|i| format!(r"line {i} C:\Users\JohnSmith")).collect(),
        };
        let md = markdown(&inp, "Windows 11 Pro (build 26300.1)", "v0.2.0", Some(40 << 30), &red());
        assert!(md.contains("- **Code:** lift_failed"));
        assert!(md.contains("- **Free space:** 40.0 GB"));
        assert!(md.contains("Last 60 log lines"));
        assert!(md.contains(r"line 99 <home>"));
        assert!(!md.contains("line 39 "));
        assert!(!md.contains("JohnSmith") && !md.contains(r"D:\Games"));
    }

    #[test]
    fn the_zip_has_the_logs_redacted() {
        let d = std::env::temp_dir().join(format!("ds-srep-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("logs")).unwrap();
        std::fs::write(d.join("logs/setup_install.log"), r"C:\Users\JohnSmith\x").unwrap();
        std::fs::write(d.join("logs/setup_events.jsonl"), r#"{"root":"D:\\Games\\DemonsSouls"}"#).unwrap();
        let z = save_zip(&d.join("r.zip"), "md", &d, "install", &red()).unwrap();
        let lim = crate::zipfile::Limits { entries: 10, file: 1 << 20, total: 1 << 22 };
        let e = crate::zipfile::read(&z, &lim).unwrap();
        let names: Vec<&str> = e.iter().map(|x| x.name.as_str()).collect();
        assert_eq!(names, ["report.md", "setup_install.log", "setup_events.jsonl"]);
        assert_eq!(String::from_utf8_lossy(&e[1].data), r"<home>\x");
        assert_eq!(String::from_utf8_lossy(&e[2].data), r#"{"root":"<install>"}"#);
    }
}
