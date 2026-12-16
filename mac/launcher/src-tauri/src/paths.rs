//! The install folder (gui_design.md 3.1, R9), checked live in Rust with setup.py's rules and
//! numbers, before any Python exists:
//! - refused: `[ ] &` (setup.py and SETUP.bat refuse them), `% !` (cmd expands them in PLAY.bat /
//!   BUILD.bat), UNC paths, a folder that cannot be written, too little free space;
//! - warned: non-ASCII characters, a path over 100 characters while Windows' long paths are off,
//!   a OneDrive-synced folder.
//!
//! And the default: the kit the launcher runs from, else `<drive>:\Games\DemonsSouls` on the fixed
//! drive with the most free space (never %LOCALAPPDATA%: hidden, and the user name is in it).

use serde::Serialize;
use std::path::{Path, PathBuf};

/// setup.py's long-path threshold.
pub const LONG_PATH: usize = 100;
/// Characters the setup refuses in the folder's path.
pub const BAD_CHARS: &[char] = &['[', ']', '&', '%', '!'];

#[derive(Serialize, Clone, Debug, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct Issue {
    /// path_chars, path_unc, not_writable, disk_space (refused); path_nonascii, path_long,
    /// path_onedrive (warnings). The window translates it.
    pub code: String,
    /// The characters found (path_chars), the length (path_long), ...
    pub detail: Option<String>,
}

fn issue(code: &str, detail: Option<String>) -> Issue {
    Issue { code: code.into(), detail }
}

#[derive(Serialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
pub struct FolderCheck {
    pub path: String,
    /// Install stays disabled while there is one.
    pub problems: Vec<Issue>,
    pub warnings: Vec<Issue>,
    pub free: Option<u64>,
    pub need: u64,
    pub exists: bool,
    /// The folder already holds a kit (SETUP.bat + setup/setup.py): the game goes there.
    pub is_kit: bool,
}

/// A kit: SETUP.bat and setup/setup.py (gui_design.md 3.1).
pub fn is_kit(p: &Path) -> bool {
    p.join("SETUP.bat").is_file() && p.join("setup").join("setup.py").is_file()
}

/// `\\server\share`, `\\?\UNC\...`, or `//server/share`.
pub fn is_unc(s: &str) -> bool {
    let n = s.replace('/', "\\");
    if let Some(rest) = n.strip_prefix(r"\\?\") {
        return rest.to_ascii_uppercase().starts_with("UNC\\");
    }
    n.starts_with(r"\\")
}

/// Under a OneDrive folder (its environment variables, or a path part named OneDrive...).
pub fn in_onedrive(p: &Path, env: &[(String, String)]) -> bool {
    let low = p.to_string_lossy().to_lowercase().replace('/', "\\");
    for (k, v) in env {
        if k.to_ascii_lowercase().starts_with("onedrive") && !v.trim().is_empty() {
            let root = v.trim().to_lowercase().replace('/', "\\");
            let root = root.trim_end_matches('\\');
            if low == root || low.starts_with(&format!("{root}\\")) {
                return true;
            }
        }
    }
    p.components().any(|c| c.as_os_str().to_string_lossy().to_lowercase().starts_with("onedrive"))
}

/// The nearest folder that exists (where a probe file can go).
pub fn existing_ancestor(p: &Path) -> Option<PathBuf> {
    let mut at = p.to_path_buf();
    loop {
        if at.is_dir() {
            return Some(at);
        }
        at = at.parent()?.to_path_buf();
        if at.as_os_str().is_empty() {
            return None;
        }
    }
}

/// A file can be made (and removed) in `p`, or in the nearest folder above it that exists.
pub fn writable(p: &Path) -> bool {
    let Some(dir) = existing_ancestor(p) else { return false };
    let probe = dir.join(format!(".ds_write_probe_{}", std::process::id()));
    match std::fs::write(&probe, b"probe") {
        Ok(()) => {
            let _ = std::fs::remove_file(&probe);
            true
        }
        Err(_) => false,
    }
}

/// The checks of 3.1 on `path` (`need`: bytes the install needs there; `long_paths`: Windows' long
/// paths are on; `env`: the environment, for OneDrive).
pub fn check_with(path: &str, need: u64, long_paths: bool, env: &[(String, String)], free: impl Fn(&Path) -> Option<u64>) -> FolderCheck {
    let p = PathBuf::from(path.trim());
    let mut problems = Vec::new();
    let mut warnings = Vec::new();
    let text = p.to_string_lossy().into_owned();
    let bad: String = text.chars().filter(|c| BAD_CHARS.contains(c)).collect::<std::collections::BTreeSet<_>>().into_iter().collect();
    if !bad.is_empty() {
        problems.push(issue("path_chars", Some(bad)));
    }
    let unc = is_unc(&text);
    if unc {
        problems.push(issue("path_unc", None));
    }
    let absolute = p.is_absolute() || (cfg!(not(windows)) && text.starts_with('/'));
    if text.is_empty() || !absolute {
        problems.push(issue("not_writable", Some("not a full path".into())));
    }
    if !text.is_ascii() {
        warnings.push(issue("path_nonascii", None));
    }
    let len = text.chars().count();
    if len > LONG_PATH && !long_paths {
        warnings.push(issue("path_long", Some(len.to_string())));
    }
    if in_onedrive(&p, env) {
        warnings.push(issue("path_onedrive", None));
    }
    let mut f = None;
    if !unc && absolute && !text.is_empty() {
        if !writable(&p) {
            problems.push(issue("not_writable", None));
        }
        f = free(&p);
        if let Some(fr) = f {
            if fr < need {
                problems.push(issue("disk_space", Some(fr.to_string())));
            }
        }
    }
    FolderCheck { exists: p.is_dir(), is_kit: is_kit(&p), path: text, problems, warnings, free: f, need }
}

/// check_with on this PC.
pub fn check(path: &str, need: u64) -> FolderCheck {
    let env: Vec<(String, String)> = std::env::vars().collect();
    check_with(path, need, crate::win::long_paths_enabled(), &env, crate::win::free_bytes)
}

/// The fixed drives (C:\, D:\, ...).
#[cfg(windows)]
pub fn fixed_drives() -> Vec<PathBuf> {
    use windows_sys::Win32::Storage::FileSystem::{GetDriveTypeW, GetLogicalDrives};
    const DRIVE_FIXED: u32 = 3;
    let mask = unsafe { GetLogicalDrives() };
    (0..26u8)
        .filter(|i| mask & (1 << i) != 0)
        .map(|i| format!("{}:\\", (b'A' + i) as char))
        .filter(|d| {
            let w: Vec<u16> = d.encode_utf16().chain(std::iter::once(0)).collect();
            unsafe { GetDriveTypeW(w.as_ptr()) == DRIVE_FIXED }
        })
        .map(PathBuf::from)
        .collect()
}
#[cfg(not(windows))]
pub fn fixed_drives() -> Vec<PathBuf> {
    Vec::new()
}

/// The default install folder: `kit` (the launcher's own folder) when it is a kit, else
/// `<drive>:\Games\DemonsSouls` on the drive (of `drives`) with the most free space.
pub fn default_folder_with(kit: Option<&Path>, drives: &[PathBuf], free: impl Fn(&Path) -> Option<u64>) -> Option<PathBuf> {
    if let Some(k) = kit.filter(|k| is_kit(k)) {
        return Some(k.to_path_buf());
    }
    drives.iter().max_by_key(|d| free(d).unwrap_or(0)).map(|d| d.join("Games").join("DemonsSouls"))
}

pub fn default_folder(kit: Option<&Path>) -> Option<PathBuf> {
    default_folder_with(kit, &fixed_drives(), crate::win::free_bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("ds-paths-{}", std::process::id())).join(name);
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }
    const GB: u64 = 1 << 30;
    fn codes(v: &[Issue]) -> Vec<&str> {
        v.iter().map(|i| i.code.as_str()).collect()
    }
    fn ck(p: &Path) -> FolderCheck {
        check_with(&p.to_string_lossy(), 14 * GB, false, &[], |_| Some(100 * GB))
    }

    #[test]
    fn a_plain_folder_passes_even_with_spaces_quotes_and_brackets_of_the_round_kind() {
        for name in ["Demon's Souls", "My Games (PS3)", "plain"] {
            let d = tmp(name);
            let c = ck(&d);
            assert!(c.problems.is_empty(), "{name}: {:?}", c.problems);
            assert!(!codes(&c.warnings).contains(&"path_nonascii"));
            assert!(c.exists && !c.is_kit);
        }
    }

    #[test]
    fn cmd_and_setup_characters_are_refused() {
        for (name, bad) in [("a[1]", "[]"), ("a&b", "&"), ("100%", "%"), ("wow!", "!")] {
            let d = tmp(name);
            let c = ck(&d);
            assert_eq!(codes(&c.problems), ["path_chars"], "{name}");
            assert_eq!(c.problems[0].detail.as_deref(), Some(bad));
        }
    }

    #[test]
    fn unc_is_refused() {
        assert!(is_unc(r"\\server\share\DS"));
        assert!(is_unc("//server/share"));
        assert!(is_unc(r"\\?\UNC\server\share"));
        assert!(!is_unc(r"\\?\C:\Games"));
        assert!(!is_unc(r"C:\Games"));
        let c = check_with(r"\\server\share\DS", GB, false, &[], |_| Some(100 * GB));
        assert!(codes(&c.problems).contains(&"path_unc"));
    }

    #[test]
    fn non_ascii_warns_and_still_works() {
        let d = tmp("Jogos Demônio");
        let c = ck(&d);
        assert!(c.problems.is_empty(), "{:?}", c.problems);
        assert_eq!(codes(&c.warnings), ["path_nonascii"]);
    }

    #[test]
    fn long_paths_warn_only_while_windows_long_paths_are_off() {
        let d = tmp(&"x".repeat(LONG_PATH));
        let s = d.to_string_lossy().into_owned();
        let off = check_with(&s, GB, false, &[], |_| Some(100 * GB));
        assert!(codes(&off.warnings).contains(&"path_long"));
        let on = check_with(&s, GB, true, &[], |_| Some(100 * GB));
        assert!(!codes(&on.warnings).contains(&"path_long"));
    }

    #[test]
    fn onedrive_is_a_warning() {
        let d = tmp("od");
        let env = vec![("OneDrive".to_string(), d.to_string_lossy().into_owned())];
        let c = check_with(&d.join("Games").to_string_lossy(), GB, true, &env, |_| Some(100 * GB));
        assert_eq!(codes(&c.warnings), ["path_onedrive"]);
        // a path is split by the system it runs on: backslashes are separators on Windows only
        #[cfg(windows)]
        assert!(in_onedrive(Path::new(r"C:\Users\x\OneDrive - Contoso\Desktop"), &[]));
        #[cfg(not(windows))]
        assert!(in_onedrive(Path::new("/Users/x/Library/CloudStorage/OneDrive-Contoso/Desktop"), &[]));
        assert!(!in_onedrive(Path::new(r"C:\Games"), &[]));
    }

    #[test]
    fn a_folder_that_does_not_exist_yet_is_probed_above_it() {
        let d = tmp("parent");
        let c = ck(&d.join("new").join("deeper"));
        assert!(c.problems.is_empty(), "{:?}", c.problems);
        assert!(!c.exists);
        assert!(std::fs::read_dir(&d).unwrap().next().is_none(), "the probe file was left behind");
    }

    #[test]
    fn too_little_space_and_relative_paths_are_refused() {
        let d = tmp("space");
        let c = check_with(&d.to_string_lossy(), 14 * GB, true, &[], |_| Some(9 * GB));
        assert_eq!(codes(&c.problems), ["disk_space"]);
        assert_eq!(c.free, Some(9 * GB));
        let r = check_with("relative\\dir", GB, true, &[], |_| Some(100 * GB));
        assert!(codes(&r.problems).contains(&"not_writable"));
    }

    #[test]
    fn the_kit_is_the_default_else_the_roomiest_drive() {
        let k = tmp("kit");
        std::fs::create_dir_all(k.join("setup")).unwrap();
        std::fs::write(k.join("SETUP.bat"), "").unwrap();
        std::fs::write(k.join("setup").join("setup.py"), "").unwrap();
        assert_eq!(default_folder_with(Some(&k), &[], |_| None), Some(k.clone()));
        assert!(ck(&k).is_kit);
        let drives = [PathBuf::from("C:\\"), PathBuf::from("D:\\")];
        let free = |p: &Path| Some(if p.to_string_lossy().starts_with('D') { 500 * GB } else { 20 * GB });
        let not_kit = tmp("notkit");
        assert_eq!(default_folder_with(Some(&not_kit), &drives, free), Some(PathBuf::from("D:\\").join("Games").join("DemonsSouls")));
    }
}
