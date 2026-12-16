//! Progress protocol v1 (docs/LAUNCHER.md, gui_design.md 4.2): the reader side.
//!
//! setup/run.py writes one event per stdout line as `@@DS ` + a JSON object; every other line is
//! log text. Lines are split on `\n` **and** `\r` (`\r\n` is one break), so the build's old `\r`
//! progress line arrives as it is drawn. Nothing here panics on bad input: invalid UTF-8 is
//! replaced, a line that is not a valid event is text.

use serde_json::Value;

/// The prefix of an event line.
pub const PREFIX: &str = "@@DS ";
/// The protocol version this launcher was written for. A higher `v` is still read (known fields).
pub const VERSION: u64 = 1;
/// A line longer than this is passed on in pieces (a runaway tool printing without newlines).
const MAX_LINE: usize = 8 << 20;

/// Bytes in, lines out (without their break).
#[derive(Default)]
pub struct Splitter {
    buf: Vec<u8>,
    /// The last byte seen was `\r`: a `\n` right after it is the same break.
    after_cr: bool,
}

impl Splitter {
    pub fn new() -> Self {
        Self::default()
    }

    /// The complete lines in `data` (with what came before it).
    pub fn push(&mut self, data: &[u8]) -> Vec<Vec<u8>> {
        let mut out = Vec::new();
        for &b in data {
            match b {
                b'\n' if self.after_cr => self.after_cr = false,
                b'\n' | b'\r' => {
                    out.push(std::mem::take(&mut self.buf));
                    self.after_cr = b == b'\r';
                }
                _ => {
                    self.after_cr = false;
                    self.buf.push(b);
                    if self.buf.len() >= MAX_LINE {
                        out.push(std::mem::take(&mut self.buf));
                    }
                }
            }
        }
        out
    }

    /// What is left at the end of the stream (a last line without a break).
    pub fn finish(&mut self) -> Option<Vec<u8>> {
        self.after_cr = false;
        (!self.buf.is_empty()).then(|| std::mem::take(&mut self.buf))
    }
}

/// The kinds of event v1 defines; anything else is `Other` (shown in the log, otherwise ignored).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Hello,
    Plan,
    Step,
    Progress,
    Download,
    BuildPlan,
    Msg,
    Error,
    Cleanup,
    Update,
    Moved,
    Status,
    Done,
    Other,
}

impl Kind {
    pub fn of(ev: &str) -> Kind {
        match ev {
            "hello" => Kind::Hello,
            "plan" => Kind::Plan,
            "step" => Kind::Step,
            "progress" => Kind::Progress,
            "download" => Kind::Download,
            "buildplan" => Kind::BuildPlan,
            "msg" => Kind::Msg,
            "error" => Kind::Error,
            "cleanup" => Kind::Cleanup,
            "update" => Kind::Update,
            "moved" => Kind::Moved,
            "status" => Kind::Status,
            "done" => Kind::Done,
            _ => Kind::Other,
        }
    }
}

/// One event: its kind and the whole JSON object (the window reads the fields it knows).
#[derive(Clone, Debug, PartialEq)]
pub struct Event {
    pub kind: Kind,
    pub v: u64,
    pub json: Value,
}

impl Event {
    pub fn ev(&self) -> &str {
        self.json.get("ev").and_then(Value::as_str).unwrap_or("")
    }
    pub fn str(&self, k: &str) -> Option<&str> {
        self.json.get(k).and_then(Value::as_str)
    }
    pub fn bool(&self, k: &str) -> Option<bool> {
        self.json.get(k).and_then(Value::as_bool)
    }
    pub fn int(&self, k: &str) -> Option<i64> {
        self.json.get(k).and_then(Value::as_i64)
    }
    /// From a newer backend than this launcher knows.
    pub fn newer(&self) -> bool {
        self.v > VERSION
    }
}

/// One line of the child's output.
#[derive(Clone, Debug, PartialEq)]
pub enum Item {
    Event(Event),
    Text(String),
}

/// A line, as event or text. `@@DS ` followed by anything but a JSON object with a string `ev`
/// is text (so nothing a tool prints can break the reader).
pub fn classify(line: &[u8]) -> Item {
    let text = String::from_utf8_lossy(line);
    if let Some(rest) = text.strip_prefix(PREFIX) {
        if let Ok(json @ Value::Object(_)) = serde_json::from_str::<Value>(rest.trim_end()) {
            if let Some(ev) = json.get("ev").and_then(Value::as_str) {
                let kind = Kind::of(ev);
                let v = json.get("v").and_then(Value::as_u64).unwrap_or(VERSION);
                return Item::Event(Event { kind, v, json });
            }
        }
    }
    Item::Text(text.into_owned())
}

/// Splitter + classify, for a whole stream.
#[derive(Default)]
pub struct Reader {
    split: Splitter,
}

impl Reader {
    pub fn new() -> Self {
        Self::default()
    }
    pub fn push(&mut self, data: &[u8]) -> Vec<Item> {
        self.split.push(data).iter().map(|l| classify(l)).collect()
    }
    pub fn finish(&mut self) -> Option<Item> {
        self.split.finish().map(|l| classify(&l))
    }
}

/// The hint the window adds to a crash: Windows' "stack buffer overrun" (0xC0000409, often an
/// antivirus hooking the process) and "access violation" (0xC0000005, memory or antivirus).
pub fn crash_hint(code: i64) -> Option<&'static str> {
    match code as u32 {
        0xC000_0409 => Some("av"),
        0xC000_0005 => Some("memory"),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn lines(chunks: &[&[u8]]) -> Vec<String> {
        let mut s = Splitter::new();
        let mut out: Vec<String> = Vec::new();
        for c in chunks {
            out.extend(s.push(c).into_iter().map(|l| String::from_utf8(l).unwrap()));
        }
        out.extend(s.finish().map(|l| String::from_utf8(l).unwrap()));
        out
    }

    #[test]
    fn splits_on_lf_cr_and_crlf() {
        assert_eq!(lines(&[b"a\nb\rc\r\nd"]), ["a", "b", "c", "d"]);
        // \r progress lines arrive one by one, as they are drawn
        assert_eq!(lines(&[b"[1/3] x\r[2/3] y\r[3/3] z\n"]), ["[1/3] x", "[2/3] y", "[3/3] z"]);
        // two breaks = an empty line between; \n\r is two breaks
        assert_eq!(lines(&[b"a\n\nb\n\rc"]), ["a", "", "b", "", "c"]);
    }

    #[test]
    fn crlf_split_across_reads_is_one_break() {
        assert_eq!(lines(&[b"a\r", b"\nb\n"]), ["a", "b"]);
        assert_eq!(lines(&[b"a\r", b"b\n"]), ["a", "b"]);
    }

    #[test]
    fn line_split_across_reads() {
        assert_eq!(lines(&[b"@@DS {\"ev\":", b"\"done\"}", b"\nnext"]), ["@@DS {\"ev\":\"done\"}", "next"]);
    }

    #[test]
    fn a_1mb_line() {
        let big = vec![b'x'; 1 << 20];
        let mut s = Splitter::new();
        assert!(s.push(&big).is_empty());
        let out = s.push(b"\n");
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].len(), 1 << 20);
    }

    #[test]
    fn a_runaway_line_comes_in_pieces() {
        let mut s = Splitter::new();
        let out = s.push(&vec![b'y'; MAX_LINE + 10]);
        assert_eq!(out.len(), 1);
        assert_eq!(s.finish().unwrap().len(), 10);
    }

    #[test]
    fn invalid_utf8_and_garbage_are_text() {
        assert_eq!(classify(b"caf\xe9"), Item::Text("caf\u{fffd}".into()));
        assert_eq!(classify(b"@@DS not json"), Item::Text("@@DS not json".into()));
        assert_eq!(classify(b"@@DS [1,2]"), Item::Text("@@DS [1,2]".into()));
        assert_eq!(classify(b"@@DS {\"v\":1}"), Item::Text("@@DS {\"v\":1}".into()));
        assert_eq!(classify(b"@@DS {\"ev\":5}"), Item::Text("@@DS {\"ev\":5}".into()));
        assert_eq!(classify(b"@@DS {\"ev\":\"done\""), Item::Text("@@DS {\"ev\":\"done\"".into()));
        assert_eq!(classify(b"  @@DS {\"ev\":\"done\"}"), Item::Text("  @@DS {\"ev\":\"done\"}".into()));
        assert_eq!(classify(b""), Item::Text(String::new()));
    }

    #[test]
    fn every_event_round_trips() {
        let evs = [
            json!({"v":1,"t":1.5,"ev":"hello","op":"install","kit":"1.8.2","pid":1234,"python":"3.13.17","root":"D:\\Games\\DS"}),
            json!({"v":1,"t":1.5,"ev":"plan","op":"install","steps":[{"id":"venv","title":"Python packages","weight":2,"state":"done"}]}),
            json!({"v":1,"t":1.5,"ev":"step","id":"game","state":"start"}),
            json!({"v":1,"t":1.5,"ev":"progress","id":"game","done":1203,"total":4410,"unit":"files"}),
            json!({"v":1,"t":1.5,"ev":"download","id":"compiler","name":"LLVM 23.1.4","host":"github.com","done":104857600,"total":293601280}),
            json!({"v":1,"t":1.5,"ev":"buildplan","compiles":322,"chunks":129,"minutes":45,"jobs":8,"big":true,"text":"BIG BUILD"}),
            json!({"v":1,"t":1.5,"ev":"msg","level":"warn","text":"Defender","code":null}),
            json!({"v":1,"t":1.5,"ev":"error","step":"game","code":"disk_space","text":"t","hint":"h","need":15032385536u64,"free":9663676416u64}),
            json!({"v":1,"t":1.5,"ev":"cleanup","freed":3650722201u64,"items":[{"path":"deps/xwin-cache","bytes":1,"action":"deleted","why":"cache"}]}),
            json!({"v":1,"t":1.5,"ev":"update","kind":"zip","current":"1","latest":"2","notes":"n","size":1,"behind":null,"dirty":false}),
            json!({"v":1,"t":1.5,"ev":"moved","to":"D:\\x","text":"t"}),
            json!({"v":1,"t":1.5,"ev":"status","kit":"1","stale":true,"lock":null}),
            json!({"v":1,"t":1.5,"ev":"done","ok":true,"exit":0}),
        ];
        let kinds = [
            Kind::Hello,
            Kind::Plan,
            Kind::Step,
            Kind::Progress,
            Kind::Download,
            Kind::BuildPlan,
            Kind::Msg,
            Kind::Error,
            Kind::Cleanup,
            Kind::Update,
            Kind::Moved,
            Kind::Status,
            Kind::Done,
        ];
        for (j, k) in evs.iter().zip(kinds) {
            let line = format!("{PREFIX}{}", serde_json::to_string(j).unwrap());
            match classify(line.as_bytes()) {
                Item::Event(e) => {
                    assert_eq!(e.kind, k, "{line}");
                    assert_eq!(&e.json, j);
                    assert_eq!(e.v, 1);
                    assert!(!e.newer());
                }
                Item::Text(t) => panic!("not an event: {t}"),
            }
        }
    }

    #[test]
    fn unknown_ev_is_other_and_v2_is_read() {
        match classify(br#"@@DS {"v":1,"ev":"sparkle","x":1}"#) {
            Item::Event(e) => assert_eq!(e.kind, Kind::Other),
            _ => panic!(),
        }
        match classify(br#"@@DS {"v":2,"ev":"done","ok":false,"exit":1,"new":"x"}"#) {
            Item::Event(e) => {
                assert_eq!(e.kind, Kind::Done);
                assert!(e.newer());
                assert_eq!(e.bool("ok"), Some(false));
                assert_eq!(e.int("exit"), Some(1));
            }
            _ => panic!(),
        }
        // a CRLF line's \r never reaches classify, but a trailing space is fine
        assert!(matches!(classify(b"@@DS {\"ev\":\"done\"} "), Item::Event(_)));
    }

    #[test]
    fn reader_keeps_order() {
        let mut r = Reader::new();
        let mut items = r.push(b"text 1\n@@DS {\"v\":1,\"ev\":\"step\",\"id\":\"game\",\"state\":\"start\"}\r\n[1/2] a\r[2/2] b\r");
        items.extend(r.push(b"@@DS {\"v\":1,\"ev\":\"done\",\"ok\":true,\"exit\":0}"));
        items.extend(r.finish());
        let shape: Vec<String> = items
            .iter()
            .map(|i| match i {
                Item::Event(e) => format!("ev:{}", e.ev()),
                Item::Text(t) => t.clone(),
            })
            .collect();
        assert_eq!(shape, ["text 1", "ev:step", "[1/2] a", "[2/2] b", "ev:done"]);
    }

    #[test]
    fn crash_hints() {
        assert_eq!(crash_hint(0xC000_0409u32 as i32 as i64), Some("av"));
        assert_eq!(crash_hint(0xC000_0005), Some("memory"));
        assert_eq!(crash_hint(1), None);
    }
}
