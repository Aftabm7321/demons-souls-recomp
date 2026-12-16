//! The portable Python and MinGit, fetched by the launcher itself before setup/run.py can run
//! (gui_design.md 4.1, R5). The pins come from the kit's `setup/deps.json` (the same file
//! fetch.ps1, build.py and setup.py read):
//! - HTTP through ureq with native-tls (Schannel on Windows: the system's root store, which
//!   antivirus HTTPS scanning and corporate proxies need; no bundled root list);
//! - the proxy from HTTPS_PROXY, else WinINET's (Internet Settings);
//! - `<dest>.download` resumes with an HTTP Range request, 3 tries, then its sha256 is checked;
//! - the zip is unpacked into `<dest>.part` and renamed to `<dest>` when complete (fetch.ps1's way),
//!   so a cut never leaves a half folder that looks installed;
//! - no PowerShell is started (a hidden `powershell -ExecutionPolicy Bypass` download is exactly
//!   what behaviour-based antivirus flags).
//!
//! Progress goes out as protocol v1 `download` events (at most 4 a second, the last one always).

use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

#[derive(Deserialize, Clone, Debug)]
pub struct Pin {
    pub name: String,
    pub url: String,
    pub sha256: Option<String>,
    #[serde(default)]
    pub size_mb: Option<u64>,
    pub unpack: String,
    pub dest: String,
    #[serde(default)]
    pub exe: Option<String>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Deps {
    pub need_gb: u64,
    #[serde(default)]
    pub need_gb_after_game: Option<u64>,
    pub deps: BTreeMap<String, Pin>,
}

/// What the launcher fetches itself, in order (protocol step ids `python`, `git`).
pub const BOOT: &[(&str, &str)] = &[("python", "python"), ("git", "mingit")];

/// Fallback pins for a kit whose setup/deps.json is missing (an older kit). The test
/// `fallback_pins_match_deps_json` fails as soon as deps.json differs.
pub const FALLBACK: &str = r#"{"need_gb":14,"need_gb_after_game":7,"deps":{
 "python":{"name":"Python 3.13.17","version":"3.13.17","url":"https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg","sha256":"dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5","size_mb":15,"unpack":"zip","dest":"deps/python","exe":"deps/python/tools/python.exe"},
 "mingit":{"name":"MinGit 2.56.0.4","version":"2.56.0.4","url":"https://github.com/git-for-windows/git/releases/download/v2.56.0.windows.4/MinGit-2.56.0.4-64-bit.zip","sha256":"e3bf78351fe777fba47ddee5950082f8a98bb0f02604fdc7ba3ee2cb68ffa877","size_mb":40,"unpack":"zip","dest":"deps/mingit","exe":"deps/mingit/cmd/git.exe"}}}"#;

/// The kit's setup/deps.json, else the fallback pins.
pub fn read_deps(root: &Path) -> Result<Deps, String> {
    let p = root.join("setup").join("deps.json");
    match fs::read_to_string(&p) {
        Ok(t) => serde_json::from_str(&t).map_err(|e| format!("{}: {e}", p.display())),
        Err(_) => serde_json::from_str(FALLBACK).map_err(|e| e.to_string()),
    }
}

/// A failure, with the protocol's error code (network, tls, download_hash, disk_space, cancelled,
/// internal) and the host, for the window's hint.
#[derive(Debug, Clone, PartialEq)]
pub struct BootError {
    pub code: &'static str,
    pub text: String,
    pub host: Option<String>,
    pub status: Option<u16>,
}

impl BootError {
    fn new(code: &'static str, text: impl Into<String>) -> Self {
        BootError { code, text: text.into(), host: None, status: None }
    }
    fn host(mut self, h: &str) -> Self {
        self.host = Some(h.to_string());
        self
    }
    /// The protocol `error` event for it.
    pub fn event(&self, step: &str) -> Value {
        json!({"v":1,"ev":"error","step":step,"code":self.code,"text":self.text,"hint":null,"host":self.host,"status":self.status})
    }
}

/// How a download runs: where its events go, whether it was cancelled, the proxy, and the wait
/// between tries (short in tests).
pub struct Ctx<'a> {
    pub emit: &'a (dyn Fn(Value) + Sync),
    pub cancelled: &'a (dyn Fn() -> bool + Sync),
    pub proxy: Option<String>,
    pub retry_wait: Duration,
}

/// The host of a URL ("api.nuget.org").
pub fn host_of(url: &str) -> String {
    let rest = url.split_once("://").map(|x| x.1).unwrap_or(url);
    let hostport = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host = hostport.rsplit_once('@').map(|x| x.1).unwrap_or(hostport);
    host.split(':').next().unwrap_or("").to_ascii_lowercase()
}

/// The proxy to use: HTTPS_PROXY (either case), else the WinINET one. `http://` is added when the
/// value has no scheme.
pub fn choose_proxy(env: &[(String, String)], wininet: Option<String>) -> Option<String> {
    let from_env = env.iter().find(|(k, v)| k.eq_ignore_ascii_case("HTTPS_PROXY") && !v.trim().is_empty()).map(|(_, v)| v.trim().to_string());
    let p = from_env.or(wininet)?;
    Some(if p.contains("://") { p } else { format!("http://{p}") })
}

/// The proxy on this PC.
pub fn system_proxy() -> Option<String> {
    let env: Vec<(String, String)> = std::env::vars().collect();
    choose_proxy(&env, crate::win::wininet_proxy())
}

fn agent(proxy: Option<&str>) -> Result<ureq::Agent, BootError> {
    use ureq::tls::{RootCerts, TlsConfig, TlsProvider};
    let tls = TlsConfig::builder().provider(TlsProvider::NativeTls).root_certs(RootCerts::PlatformVerifier).build();
    let proxy = match proxy {
        Some(p) => Some(ureq::Proxy::new(p).map_err(|e| BootError::new("network", format!("the proxy {p}: {e}")))?),
        None => None,
    };
    Ok(ureq::Agent::config_builder()
        .tls_config(tls)
        .proxy(proxy)
        .http_status_as_error(false)
        .timeout_connect(Some(Duration::from_secs(20)))
        .timeout_recv_body(Some(Duration::from_secs(60)))
        .user_agent("demons-souls-launcher")
        .build()
        .into())
}

fn classify(e: &ureq::Error, host: &str) -> BootError {
    use ureq::Error as E;
    let code = match e {
        E::Tls(_) | E::NativeTls(_) | E::Der(_) | E::TlsRequired => "tls",
        E::Io(io) if io.raw_os_error() == Some(112) || io.raw_os_error() == Some(28) => "disk_space",
        _ => "network",
    };
    BootError::new(code, format!("{host}: {e}")).host(host)
}

/// Sends `download` events at most 4 a second (the last one always).
struct Ticker<'a> {
    ctx: &'a Ctx<'a>,
    id: String,
    name: String,
    host: String,
    last: Option<Instant>,
}

impl Ticker<'_> {
    fn tick(&mut self, done: u64, total: Option<u64>, force: bool) {
        let now = Instant::now();
        if !force && self.last.is_some_and(|l| now.duration_since(l) < Duration::from_millis(250)) {
            return;
        }
        self.last = Some(now);
        (self.ctx.emit)(json!({"v":1,"ev":"download","id":self.id,"name":self.name,"host":self.host,"done":done,"total":total}));
    }
}

fn sha256_file(p: &Path) -> std::io::Result<String> {
    let mut f = fs::File::open(p)?;
    let mut h = Sha256::new();
    let mut buf = vec![0u8; 1 << 16];
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(h.finalize().iter().map(|b| format!("{b:02x}")).collect())
}

enum Try {
    Done,
    /// Keep the partial file and try again.
    Again(BootError),
}

fn one_try(agent: &ureq::Agent, url: &str, file: &Path, t: &mut Ticker) -> Result<Try, BootError> {
    let host = t.host.clone();
    let have = fs::metadata(file).map(|m| m.len()).unwrap_or(0);
    let mut req = agent.get(url);
    if have > 0 {
        req = req.header("Range", format!("bytes={have}-"));
    }
    let mut resp = match req.call() {
        Ok(r) => r,
        Err(e) => {
            let be = classify(&e, &host);
            return if be.code == "network" { Ok(Try::Again(be)) } else { Err(be) };
        }
    };
    let status = resp.status().as_u16();
    let len = resp.headers().get("content-length").and_then(|v| v.to_str().ok()).and_then(|v| v.parse::<u64>().ok());
    let (mut out, start, total) = match status {
        206 if have > 0 => (fs::OpenOptions::new().append(true).open(file).map_err(|e| BootError::new("internal", format!("{}: {e}", file.display())))?, have, len.map(|l| l + have)),
        200 => (fs::File::create(file).map_err(|e| BootError::new("internal", format!("{}: {e}", file.display())))?, 0, len),
        416 => {
            // the range is past the end: the partial file is wrong, start over
            let _ = fs::remove_file(file);
            return Ok(Try::Again(BootError::new("network", format!("{host}: HTTP 416")).host(&host)));
        }
        s => {
            let mut e = BootError::new("network", format!("{url}: HTTP {s}")).host(&host);
            e.status = Some(s);
            // a 404 or 403 will not change on a retry; a 5xx may
            return if s >= 500 || s == 429 { Ok(Try::Again(e)) } else { Err(e) };
        }
    };
    let mut done = start;
    t.tick(done, total, true);
    let mut body = resp.body_mut().as_reader();
    let mut buf = vec![0u8; 1 << 16];
    loop {
        if (t.ctx.cancelled)() {
            return Err(BootError::new("cancelled", "cancelled"));
        }
        let n = match body.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) => {
                let _ = out.flush();
                return Ok(Try::Again(BootError::new("network", format!("{host}: {e}")).host(&host)));
            }
        };
        out.write_all(&buf[..n]).map_err(|e| {
            let code = if matches!(e.raw_os_error(), Some(112) | Some(28)) { "disk_space" } else { "internal" };
            BootError::new(code, format!("{}: {e}", file.display()))
        })?;
        done += n as u64;
        t.tick(done, total, false);
    }
    out.flush().map_err(|e| BootError::new("internal", e.to_string()))?;
    t.tick(done, total, true);
    if let Some(tot) = total {
        if done < tot {
            return Ok(Try::Again(BootError::new("network", format!("{host}: the download stopped at {done} of {tot} bytes")).host(&host)));
        }
    }
    Ok(Try::Done)
}

/// Download `url` to `file` (resuming what is there), 3 tries, then check `sha256`. A file that
/// does not match is deleted; when it was a resumed one it is fetched once more from the start.
pub fn download(url: &str, file: &Path, sha256: Option<&str>, id: &str, name: &str, ctx: &Ctx) -> Result<(), BootError> {
    let host = host_of(url);
    let agent = agent(ctx.proxy.as_deref())?;
    let mut t = Ticker { ctx, id: id.into(), name: name.into(), host: host.clone(), last: None };
    if let Some(d) = file.parent() {
        fs::create_dir_all(d).map_err(|e| BootError::new("not_writable", format!("{}: {e}", d.display())))?;
    }
    let mut fresh_retry = true;
    loop {
        let mut last = None;
        let mut ok = false;
        for i in 0..3 {
            if (ctx.cancelled)() {
                return Err(BootError::new("cancelled", "cancelled"));
            }
            match one_try(&agent, url, file, &mut t)? {
                Try::Done => {
                    ok = true;
                    break;
                }
                Try::Again(e) => {
                    last = Some(e);
                    if i < 2 {
                        std::thread::sleep(ctx.retry_wait * (i + 1));
                    }
                }
            }
        }
        if !ok {
            return Err(last.unwrap_or_else(|| BootError::new("network", host.clone()).host(&host)));
        }
        let Some(want) = sha256 else { return Ok(()) };
        let got = sha256_file(file).map_err(|e| BootError::new("internal", e.to_string()))?;
        if got.eq_ignore_ascii_case(want.trim()) {
            return Ok(());
        }
        let _ = fs::remove_file(file);
        if fresh_retry {
            fresh_retry = false;
            continue;
        }
        return Err(BootError::new("download_hash", format!("{name}: the download from {host} does not match its checksum")).host(&host));
    }
}

/// A zip entry's name as a safe relative path (no `..`, no drive, no root).
fn safe_rel(name: &str) -> Option<PathBuf> {
    let mut p = PathBuf::new();
    for part in name.split('/') {
        match part {
            "" | "." => continue,
            ".." => return None,
            s if s.contains(':') || s.contains('\\') => return None,
            s => p.push(s),
        }
    }
    (!p.as_os_str().is_empty()).then_some(p)
}

/// Unpack `zip` into `dest` through `dest.part`.
pub fn unpack_zip(zip: &Path, dest: &Path) -> Result<(), BootError> {
    let lim = crate::zipfile::Limits { entries: 50_000, file: 512 << 20, total: 2 << 30 };
    let entries = crate::zipfile::read(zip, &lim).map_err(|e| BootError::new("internal", e))?;
    let part = part_dir(dest);
    let _ = fs::remove_dir_all(&part);
    for e in entries {
        let Some(rel) = safe_rel(&e.name) else {
            return Err(BootError::new("internal", format!("{}: unsafe name in the archive: {}", zip.display(), e.name)));
        };
        let p = part.join(rel);
        if let Some(d) = p.parent() {
            fs::create_dir_all(d).map_err(|er| BootError::new("internal", format!("{}: {er}", d.display())))?;
        }
        fs::write(&p, &e.data).map_err(|er| {
            let code = if matches!(er.raw_os_error(), Some(112) | Some(28)) { "disk_space" } else { "internal" };
            BootError::new(code, format!("{}: {er}", p.display()))
        })?;
    }
    if dest.exists() {
        fs::remove_dir_all(dest).map_err(|e| BootError::new("file_in_use", format!("{}: {e}", dest.display())))?;
    }
    rename_retry(&part, dest)
}

/// Defender holds new files open while it scans them: a rename is tried for a few seconds.
fn rename_retry(from: &Path, to: &Path) -> Result<(), BootError> {
    let mut last = None;
    for _ in 0..20 {
        match fs::rename(from, to) {
            Ok(()) => return Ok(()),
            Err(e) => last = Some(e),
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    let e = last.unwrap();
    Err(BootError::new("file_in_use", format!("{} -> {}: {e}", from.display(), to.display())))
}

fn part_dir(dest: &Path) -> PathBuf {
    let mut s = dest.as_os_str().to_owned();
    s.push(".part");
    PathBuf::from(s)
}

fn download_file(dest: &Path) -> PathBuf {
    let mut s = dest.as_os_str().to_owned();
    s.push(".download");
    PathBuf::from(s)
}

/// The pin's file that proves it is there (exe), else its folder.
pub fn present(root: &Path, pin: &Pin) -> bool {
    match &pin.exe {
        Some(e) => root.join(e).is_file(),
        None => root.join(&pin.dest).is_dir(),
    }
}

/// Fetch one pin into the kit unless it is there. Ok(true) = it was fetched now.
pub fn ensure(root: &Path, id: &str, pin: &Pin, ctx: &Ctx) -> Result<bool, BootError> {
    if present(root, pin) {
        return Ok(false);
    }
    if pin.unpack != "zip" {
        return Err(BootError::new("internal", format!("{}: unpack {} is not supported by the launcher", pin.name, pin.unpack)));
    }
    // what the launcher runs before anything else checks it: never a download without its SHA-256, and
    // never a folder outside deps\ (unpack_zip replaces it whole)
    if pin.sha256.as_deref().is_none_or(|h| h.len() != 64 || !h.bytes().all(|b| b.is_ascii_hexdigit())) {
        return Err(BootError::new("internal", format!("{}: setup/deps.json has no SHA-256 for it", pin.name)));
    }
    let under_deps = safe_rel(&pin.dest.replace('\\', "/")).is_some_and(|r| r.starts_with("deps") && r.components().count() >= 2);
    if !under_deps {
        return Err(BootError::new("internal", format!("{}: setup/deps.json's dest {} is not a folder in deps", pin.name, pin.dest)));
    }
    let dest = root.join(&pin.dest);
    let file = download_file(&dest);
    download(&pin.url, &file, pin.sha256.as_deref(), id, &pin.name, ctx)?;
    unpack_zip(&file, &dest)?;
    let _ = fs::remove_file(&file);
    if !present(root, pin) {
        return Err(BootError::new("quarantined", format!("{}: {} is missing after unpacking", pin.name, pin.exe.as_deref().unwrap_or(&pin.dest))));
    }
    Ok(true)
}

/// What still has to be fetched before run.py can start (step ids of `BOOT`).
pub fn missing(root: &Path) -> Vec<&'static str> {
    let Ok(deps) = read_deps(root) else { return BOOT.iter().map(|x| x.0).collect() };
    BOOT.iter().filter(|(_, key)| deps.deps.get(*key).is_none_or(|p| !present(root, p))).map(|x| x.0).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::BufRead;
    use std::net::TcpListener;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{Arc, Mutex};

    /// A tiny HTTP/1.1 server for one file: honours Range, can cut the first `cut` responses after
    /// half the body, 404s other paths, and records each request line.
    struct Server {
        url: String,
        hits: Arc<AtomicUsize>,
        lines: Arc<Mutex<Vec<String>>>,
    }

    fn serve(body: Vec<u8>, cut: usize) -> Server {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap();
        let hits = Arc::new(AtomicUsize::new(0));
        let lines = Arc::new(Mutex::new(Vec::new()));
        let (h2, l2) = (hits.clone(), lines.clone());
        std::thread::spawn(move || {
            for s in l.incoming() {
                let Ok(mut s) = s else { continue };
                let mut r = std::io::BufReader::new(s.try_clone().unwrap());
                let mut first = String::new();
                let mut range = None;
                // a proxy's CONNECT: say yes, then the tunnelled request comes on the same socket
                for _ in 0..2 {
                    first.clear();
                    range = None;
                    if r.read_line(&mut first).is_err() {
                        break;
                    }
                    loop {
                        let mut h = String::new();
                        if r.read_line(&mut h).is_err() || h.trim().is_empty() {
                            break;
                        }
                        if let Some(v) = h.to_ascii_lowercase().strip_prefix("range: bytes=") {
                            range = v.trim().trim_end_matches('-').parse::<usize>().ok();
                        }
                    }
                    l2.lock().unwrap().push(first.trim().to_string());
                    if !first.starts_with("CONNECT ") {
                        break;
                    }
                    let _ = s.write_all(b"HTTP/1.1 200 Connection established\r\n\r\n");
                }
                let n = h2.fetch_add(1, Ordering::SeqCst);
                if !first.contains("/file") {
                    let _ = s.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                    continue;
                }
                let from = range.unwrap_or(0).min(body.len());
                let part = &body[from..];
                let head = if range.is_some() {
                    format!("HTTP/1.1 206 Partial Content\r\nContent-Length: {}\r\nContent-Range: bytes {from}-{}/{}\r\nConnection: close\r\n\r\n", part.len(), body.len() - 1, body.len())
                } else {
                    format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", part.len())
                };
                let _ = s.write_all(head.as_bytes());
                if n < cut {
                    let _ = s.write_all(&part[..part.len() / 2]);
                    let _ = s.flush();
                    drop(s);
                    continue;
                }
                let _ = s.write_all(part);
            }
        });
        Server { url: format!("http://{addr}/file"), hits, lines }
    }

    fn sha(b: &[u8]) -> String {
        Sha256::digest(b).iter().map(|x| format!("{x:02x}")).collect()
    }

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("ds-boot-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    struct Events(Mutex<Vec<Value>>);
    impl Events {
        fn new() -> Self {
            Events(Mutex::new(Vec::new()))
        }
        fn last_done(&self) -> u64 {
            self.0.lock().unwrap().last().and_then(|v| v["done"].as_u64()).unwrap_or(0)
        }
    }

    fn ctx<'a>(ev: &'a Events, proxy: Option<String>) -> Ctx<'a> {
        let emit: &'a (dyn Fn(Value) + Sync) = Box::leak(Box::new(move |v: Value| ev.0.lock().unwrap().push(v)));
        Ctx { emit, cancelled: &|| false, proxy, retry_wait: Duration::from_millis(10) }
    }

    fn data(n: usize) -> Vec<u8> {
        (0..n).map(|i| (i * 7 % 251) as u8).collect()
    }

    #[test]
    fn a_good_download_with_events() {
        let body = data(300_000);
        let srv = serve(body.clone(), 0);
        let d = tmp("good");
        let ev = Events::new();
        download(&srv.url, &d.join("f"), Some(&sha(&body)), "python", "Python", &ctx(&ev, None)).unwrap();
        assert_eq!(fs::read(d.join("f")).unwrap(), body);
        let evs = ev.0.lock().unwrap();
        assert!(evs.iter().all(|e| e["ev"] == "download" && e["id"] == "python" && e["host"] == "127.0.0.1"));
        assert_eq!(evs.last().unwrap()["done"], 300_000);
        assert_eq!(evs.last().unwrap()["total"], 300_000);
    }

    #[test]
    fn a_bad_hash_is_refused_and_deleted() {
        let body = data(1000);
        let srv = serve(body, 0);
        let d = tmp("hash");
        let ev = Events::new();
        let e = download(&srv.url, &d.join("f"), Some(&"0".repeat(64)), "python", "Python", &ctx(&ev, None)).unwrap_err();
        assert_eq!(e.code, "download_hash");
        assert_eq!(e.host.as_deref(), Some("127.0.0.1"));
        assert!(!d.join("f").exists());
        assert_eq!(srv.hits.load(Ordering::SeqCst), 2, "a mismatch is fetched once more from the start");
    }

    #[test]
    fn a_cut_download_resumes_with_a_range() {
        let body = data(200_000);
        let srv = serve(body.clone(), 1);
        let d = tmp("cut");
        let ev = Events::new();
        download(&srv.url, &d.join("f"), Some(&sha(&body)), "git", "MinGit", &ctx(&ev, None)).unwrap();
        assert_eq!(fs::read(d.join("f")).unwrap(), body);
        assert_eq!(srv.hits.load(Ordering::SeqCst), 2);
        assert_eq!(ev.last_done(), 200_000);
    }

    #[test]
    fn a_part_left_by_a_killed_run_resumes() {
        let body = data(100_000);
        let srv = serve(body.clone(), 0);
        let d = tmp("killed");
        fs::write(d.join("f"), &body[..40_000]).unwrap();
        let ev = Events::new();
        download(&srv.url, &d.join("f"), Some(&sha(&body)), "git", "MinGit", &ctx(&ev, None)).unwrap();
        assert_eq!(fs::read(d.join("f")).unwrap(), body);
        let first = ev.0.lock().unwrap()[0].clone();
        assert_eq!(first["done"], 40_000, "it started where the part ended");
    }

    #[test]
    fn a_404_is_a_network_error_with_its_host_and_no_retry() {
        let srv = serve(data(10), 0);
        let d = tmp("404");
        let ev = Events::new();
        let e = download(&srv.url.replace("/file", "/nope"), &d.join("f"), None, "python", "Python", &ctx(&ev, None)).unwrap_err();
        assert_eq!(e.code, "network");
        assert_eq!(e.status, Some(404));
        assert_eq!(e.host.as_deref(), Some("127.0.0.1"));
        assert_eq!(srv.hits.load(Ordering::SeqCst), 1);
    }

    #[test]
    fn offline_is_a_network_error() {
        // a port nothing listens on
        let port = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
        let d = tmp("offline");
        let ev = Events::new();
        let e = download(&format!("http://127.0.0.1:{port}/file"), &d.join("f"), None, "python", "Python", &ctx(&ev, None)).unwrap_err();
        assert_eq!(e.code, "network");
        assert_eq!(e.host.as_deref(), Some("127.0.0.1"));
    }

    #[test]
    fn the_proxy_gets_the_request() {
        let body = data(5000);
        let proxy = serve(body.clone(), 0);
        let proxy_addr = proxy.url.trim_end_matches("/file").to_string();
        let d = tmp("proxy");
        let ev = Events::new();
        let p = choose_proxy(&[("https_proxy".into(), proxy_addr.trim_start_matches("http://").into())], None);
        assert_eq!(p.as_deref(), Some(proxy_addr.as_str()));
        download("http://ds-test.invalid/file", &d.join("f"), Some(&sha(&body)), "python", "Python", &ctx(&ev, p)).unwrap();
        // ureq tunnels through the proxy (CONNECT host:port), then asks for the file inside it
        let lines = proxy.lines.lock().unwrap();
        assert!(lines[0].starts_with("CONNECT ds-test.invalid:80"), "{lines:?}");
        assert!(lines[1].contains("/file"), "{lines:?}");
    }

    #[test]
    fn proxy_choice() {
        assert_eq!(choose_proxy(&[], None), None);
        assert_eq!(choose_proxy(&[], Some("corp:3128".into())).as_deref(), Some("http://corp:3128"));
        assert_eq!(choose_proxy(&[("HTTPS_PROXY".into(), "http://e:1".into())], Some("corp:3128".into())).as_deref(), Some("http://e:1"));
        assert_eq!(choose_proxy(&[("HTTPS_PROXY".into(), " ".into())], None), None);
    }

    #[test]
    fn hosts() {
        assert_eq!(host_of("https://api.nuget.org/v3/x"), "api.nuget.org");
        assert_eq!(host_of("http://u:p@Example.com:8080/x?y"), "example.com");
        assert_eq!(host_of("http://127.0.0.1:5/file"), "127.0.0.1");
    }

    fn zip_with(path: &Path, files: &[(&str, &[u8])]) {
        let entries: Vec<crate::zipfile::Entry> = files.iter().map(|(n, d)| crate::zipfile::Entry { name: n.to_string(), data: d.to_vec(), mtime: 0 }).collect();
        crate::zipfile::write(path, &entries).unwrap();
    }

    #[test]
    fn ensure_refuses_a_pin_without_a_hash_or_outside_deps() {
        let root = std::env::temp_dir().join(format!("ds_boot_pin_{}", std::process::id()));
        let _ = fs::create_dir_all(&root);
        let noop = |_v: Value| {};
        let never = || false;
        let ctx = Ctx { emit: &noop, cancelled: &never, proxy: None, retry_wait: Duration::from_millis(1) };
        let good = "0".repeat(64);
        for (sha, dest) in [(None, "deps/python"), (Some("abc".to_string()), "deps/python"), (Some(good.clone()), ".."), (Some(good.clone()), "deps"), (Some(good.clone()), "")] {
            let pin = Pin { name: "P".into(), url: "http://127.0.0.1:9/x".into(), sha256: sha, size_mb: None, unpack: "zip".into(), dest: dest.into(), exe: Some("deps/python/tools/python.exe".into()) };
            let e = ensure(&root, "python", &pin, &ctx).unwrap_err();
            assert_eq!(e.code, "internal", "{dest}");
        }
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn ensure_downloads_unpacks_and_then_skips() {
        let d = tmp("ensure");
        let z = tmp("ensure-src").join("py.zip");
        zip_with(&z, &[("tools/python.exe", b"MZ fake"), ("[Content_Types].xml", b"<x/>")]);
        let body = fs::read(&z).unwrap();
        let srv = serve(body.clone(), 0);
        let pin = Pin { name: "Python".into(), url: srv.url.clone(), sha256: Some(sha(&body)), size_mb: Some(1), unpack: "zip".into(), dest: "deps/python".into(), exe: Some("deps/python/tools/python.exe".into()) };
        let ev = Events::new();
        assert!(ensure(&d, "python", &pin, &ctx(&ev, None)).unwrap());
        assert_eq!(fs::read(d.join("deps/python/tools/python.exe")).unwrap(), b"MZ fake");
        assert!(!d.join("deps/python.part").exists() && !d.join("deps/python.download").exists());
        // a good file is not downloaded again
        assert!(!ensure(&d, "python", &pin, &ctx(&ev, None)).unwrap());
        assert_eq!(srv.hits.load(Ordering::SeqCst), 1);
    }

    #[test]
    fn unsafe_names_are_refused() {
        assert!(safe_rel("../x").is_none());
        assert!(safe_rel("a/../../x").is_none());
        assert!(safe_rel("C:/x").is_none());
        assert_eq!(safe_rel("/a//b/./c"), Some(PathBuf::from("a").join("b").join("c")));
        let z = tmp("evil").join("e.zip");
        zip_with(&z, &[("../evil.txt", b"x")]);
        let e = unpack_zip(&z, &tmp("evil-out").join("d")).unwrap_err();
        assert_eq!(e.code, "internal");
    }

    #[test]
    fn a_cancel_stops_it() {
        let srv = serve(data(10), 0);
        let d = tmp("cancel");
        let ev = Events::new();
        let mut c = ctx(&ev, None);
        c.cancelled = &|| true;
        assert_eq!(download(&srv.url, &d.join("f"), None, "python", "Python", &c).unwrap_err().code, "cancelled");
    }

    /// The fallback pins must match the kit's deps.json (a test that fails once deps.json changes).
    #[test]
    fn fallback_pins_match_deps_json() {
        let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
        let Ok(t) = fs::read_to_string(repo.join("setup/deps.json")) else { return };
        let real: Deps = serde_json::from_str(&t).unwrap();
        let fb: Deps = serde_json::from_str(FALLBACK).unwrap();
        assert_eq!(real.need_gb, fb.need_gb);
        assert_eq!(real.need_gb_after_game, fb.need_gb_after_game);
        for (_, key) in BOOT {
            let (a, b) = (&real.deps[*key], &fb.deps[*key]);
            assert_eq!((&a.url, &a.sha256, &a.dest, &a.exe, &a.unpack), (&b.url, &b.sha256, &b.dest, &b.exe, &b.unpack), "{key}");
        }
        assert_eq!(missing(Path::new("/no/such/kit")), ["python", "git"]);
    }
}
