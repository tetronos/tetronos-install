// State and logic of the installer TUI. No rendering, no terminal: unit testable.
use std::io::{BufRead, BufReader, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::process::{Command, Stdio};
use std::sync::mpsc::{Receiver, channel};

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Screen {
    Disk,
    User,
    Options,
    Confirm,
    Install,
    Done,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Disk {
    pub path: String,
    pub size: u64,
    pub model: String,
    pub bus: String,
    pub serial: String,
    /// What is on it now, one line for each partition.
    pub content: Vec<String>,
}

pub const MIN_DISK: u64 = 8 * 1024 * 1024 * 1024;

pub const FIELDS: [&str; 4] = ["Username", "Password", "Password again", "Hostname"];

pub struct App {
    pub screen: Screen,
    pub disks: Vec<Disk>,
    pub disk_sel: usize,
    pub image: Option<(String, String)>, // (file, size): test mode, skips the Disk screen
    pub fields: [String; 4],
    pub field_sel: usize,
    pub autologin: bool,
    pub invite: String,
    pub opt_sel: usize, // 0 autologin, 1 invite
    pub confirm: String,
    pub error: String,
    pub steps: Vec<String>,
    pub log: Vec<String>,
    pub rx: Option<Receiver<Msg>>,
    pub status: Option<i32>,
    pub check: Check,
    pub check_log: Vec<String>,
    check_rx: Option<Receiver<Msg>>,
    pub quit: bool,
    pub reboot: bool,
}

pub enum Msg {
    Line(String),
    Exit(i32),
}

/// The checks before the erase. Only `Passed` lets the install start.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Check {
    Running,
    Passed,
    Failed,
}

impl App {
    pub fn new(image: Option<(String, String)>) -> Self {
        let disks = if image.is_some() { vec![] } else { list_disks() };
        App {
            screen: if image.is_some() { Screen::User } else { Screen::Disk },
            disks,
            disk_sel: 0,
            image,
            fields: [String::new(), String::new(), String::new(), default_hostname()],
            field_sel: 0,
            autologin: false,
            invite: String::new(),
            opt_sel: 0,
            confirm: String::new(),
            error: String::new(),
            steps: vec![],
            log: vec![],
            rx: None,
            status: None,
            check: Check::Running,
            check_log: vec![],
            check_rx: None,
            quit: false,
            reboot: false,
        }
    }

    /// What the user must type on the Confirm screen.
    pub fn confirm_word(&self) -> String {
        match (&self.image, self.disks.get(self.disk_sel)) {
            (Some(_), _) => "yes".into(),
            (None, Some(d)) => d.path.trim_start_matches("/dev/").to_string(),
            _ => String::new(),
        }
    }

    pub fn validate_user(&self) -> Result<(), String> {
        valid_username(&self.fields[0])?;
        if self.fields[1].is_empty() {
            return Err("password must not be empty".into());
        }
        if self.fields[1] != self.fields[2] {
            return Err("passwords differ".into());
        }
        valid_hostname(&self.fields[3])
    }

    pub fn validate_options(&self) -> Result<(), String> {
        if !self.invite.is_empty() && !std::path::Path::new(&self.invite).is_file() {
            return Err(format!("invite file not found: {}", self.invite));
        }
        Ok(())
    }

    pub fn next(&mut self) {
        self.error.clear();
        match self.screen {
            Screen::Disk => {
                if self.disks.is_empty() {
                    self.error = "no usable disk (whole disks of 8 GiB or more, other than the live medium)".into();
                } else {
                    self.screen = Screen::User;
                }
            }
            Screen::User => match self.validate_user() {
                Ok(()) => self.screen = Screen::Options,
                Err(e) => self.error = e,
            },
            Screen::Options => match self.validate_options() {
                Ok(()) => {
                    self.screen = Screen::Confirm;
                    self.start_check();
                }
                Err(e) => self.error = e,
            },
            Screen::Confirm => {
                if self.check != Check::Passed {
                    self.error = if self.check == Check::Running { "wait for the checks" } else { "a check failed, nothing can be installed. Esc goes back" }.into();
                } else if self.confirm == self.confirm_word() {
                    if let Err(e) = self.start() {
                        self.error = e;
                    }
                } else {
                    self.error = format!("type {} to confirm", self.confirm_word());
                }
            }
            _ => {}
        }
    }

    pub fn back(&mut self) {
        self.error.clear();
        self.screen = match self.screen {
            Screen::User if self.image.is_none() => Screen::Disk,
            Screen::Options => Screen::User,
            Screen::Confirm => {
                // Another disk may be chosen now: the old result is worth nothing.
                (self.check, self.check_rx) = (Check::Running, None);
                self.confirm.clear();
                Screen::Options
            }
            s => s,
        };
    }

    /// Engine arguments. The password is never here (password file).
    pub fn engine_args(&self, pwfile: &str) -> Vec<String> {
        let mut a: Vec<String> = vec![
            "--yes".into(),
            "--user".into(),
            self.fields[0].clone(),
            "--hostname".into(),
            self.fields[3].clone(),
            "--password-file".into(),
            pwfile.into(),
        ];
        if self.autologin {
            a.push("--autologin".into());
        }
        if !self.invite.is_empty() {
            a.push("--invite-file".into());
            a.push(self.invite.clone());
        }
        match &self.image {
            Some((f, s)) => {
                a.push("--target-image".into());
                a.push(f.clone());
                a.push("--size".into());
                a.push(s.clone());
            }
            None => self.push_disk(&mut a),
        }
        a
    }

    /// The disk, with its serial number: names like sda can move to another
    /// disk when something is plugged in, and the engine refuses that one.
    fn push_disk(&self, a: &mut Vec<String>) {
        let d = &self.disks[self.disk_sel];
        if !d.serial.is_empty() {
            a.extend(["--disk-serial".into(), d.serial.clone()]);
        }
        a.push(d.path.clone());
    }

    /// Let the engine check the disk and the install medium. It writes nothing.
    fn start_check(&mut self) {
        (self.check, self.check_rx) = (Check::Running, None);
        self.check_log.clear();
        self.confirm.clear();
        let mut a = vec!["--check".to_string()];
        match &self.image {
            Some((f, s)) => a.extend(["--target-image".into(), f.clone(), "--size".into(), s.clone()]),
            None => self.push_disk(&mut a),
        }
        match run_engine(&a, &[]) {
            Ok(rx) => self.check_rx = Some(rx),
            Err(e) => {
                self.check = Check::Failed;
                self.check_log.push(e);
            }
        }
    }

    /// After a failure: back to the choice of the disk, with all answers kept.
    pub fn try_again(&mut self) {
        (self.status, self.rx) = (None, None);
        self.steps.clear();
        self.log.clear();
        self.confirm.clear();
        self.screen = if self.image.is_none() { Screen::Disk } else { Screen::User };
    }

    fn start(&mut self) -> Result<(), String> {
        let _ = std::fs::remove_file(LOG);
        let pwfile = "/run/tetronos-install-tui.pw".to_string();
        let _ = std::fs::remove_file(&pwfile);
        let mut f = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&pwfile)
            .map_err(|e| format!("password file: {e}"))?;
        writeln!(f, "{}", self.fields[1]).map_err(|e| e.to_string())?;
        drop(f);
        let rx = run_engine(&self.engine_args(&pwfile), &[("TETRONOS_MEDIUM_READ", "1")]).inspect_err(|_| {
            let _ = std::fs::remove_file(&pwfile);
        })?;
        self.rx = Some(rx);
        self.screen = Screen::Install;
        Ok(())
    }

    /// Drain engine messages. Called every tick.
    pub fn poll(&mut self) {
        while let Some(m) = self.check_rx.as_ref().and_then(|rx| rx.try_recv().ok()) {
            match m {
                Msg::Line(l) => self.check_log.push(clean(&l)),
                Msg::Exit(c) => self.check = if c == 0 { Check::Passed } else { Check::Failed },
            }
        }
        let Some(rx) = &self.rx else { return };
        while let Ok(m) = rx.try_recv() {
            match m {
                Msg::Line(l) => {
                    let l = clean(&l);
                    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).mode(0o600).open(LOG) {
                        let _ = writeln!(f, "{l}");
                    }
                    if let Some(s) = l.strip_prefix("== ") {
                        self.steps.push(s.to_string());
                    }
                    self.log.push(l);
                    if self.log.len() > 500 {
                        self.log.remove(0);
                    }
                }
                Msg::Exit(c) => {
                    self.status = Some(c);
                    self.screen = Screen::Done;
                }
            }
        }
    }
}

/// Start the engine. Its output and its end come through the channel.
fn run_engine(args: &[String], env: &[(&str, &str)]) -> Result<Receiver<Msg>, String> {
    let bin = std::env::var("TETRONOS_INSTALL_BIN").unwrap_or_else(|_| "tetronos-install".into());
    let mut child = Command::new(bin)
        .args(args)
        .envs(env.iter().copied())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot start the installer: {e}"))?;
    let (tx, rx) = channel();
    let (out, err) = (child.stdout.take().unwrap(), child.stderr.take().unwrap());
    let reader = |r: Box<dyn std::io::Read + Send>| {
        let tx = tx.clone();
        std::thread::spawn(move || {
            for l in BufReader::new(r).lines().map_while(Result::ok) {
                let _ = tx.send(Msg::Line(l));
            }
        })
    };
    let readers = [reader(Box::new(out)), reader(Box::new(err))];
    std::thread::spawn(move || {
        for h in readers {
            let _ = h.join();
        }
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        let _ = std::fs::remove_file("/run/tetronos-install-tui.pw");
        let _ = tx.send(Msg::Exit(code));
    });
    Ok(rx)
}

/// All messages of the engine, for when something goes wrong.
pub const LOG: &str = "/run/tetronos-install.log";

/// A line as a terminal would show it in the end: a progress display goes back
/// to the start of the line again and again. No control characters, they would
/// move the cursor.
fn clean(l: &str) -> String {
    let last = l.rsplit('\r').find(|p| !p.trim().is_empty()).unwrap_or_default();
    last.replace('\t', "    ").chars().filter(|c| !c.is_control()).collect()
}

pub fn valid_username(u: &str) -> Result<(), String> {
    let ok = !u.is_empty()
        && u.len() <= 32
        && u.chars().next().is_some_and(|c| c.is_ascii_lowercase() || c == '_')
        && u.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_' || c == '-');
    if ok { Ok(()) } else { Err("username: lowercase letters, digits, _ and -, starting with a letter".into()) }
}

/// tetronos- and four random hex digits: each machine gets its own default
/// name, because the tetron mesh names a peer after the OS hostname.
pub fn default_hostname() -> String {
    use std::io::Read;
    let mut b = [0u8; 2];
    let ok = std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut b)).is_ok();
    if !ok {
        // No /dev/urandom: the clock's nanoseconds are random enough for a name.
        let n = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.subsec_nanos());
        b = [(n >> 8) as u8, n as u8];
    }
    format!("tetronos-{:02x}{:02x}", b[0], b[1])
}

pub fn valid_hostname(h: &str) -> Result<(), String> {
    let ok = !h.is_empty() && h.len() <= 63 && h.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '.');
    if ok { Ok(()) } else { Err("hostname: letters, digits, - and .".into()) }
}

/// Whole disks of at least MIN_DISK, except the one holding the live medium or the running root, from `lsblk -J -b` output.
pub fn parse_disks(json: &str) -> Vec<Disk> {
    fn is_live(m: &str) -> bool {
        m == "/" || m.starts_with("/run/live") || m.starts_with("/usr/lib/live") || m.starts_with("/lib/live")
    }
    fn mounted(n: &serde_json::Value) -> bool {
        let own = n["mountpoints"].as_array().is_some_and(|a| a.iter().any(|m| m.as_str().is_some_and(is_live)));
        own || n["children"].as_array().is_some_and(|c| c.iter().any(mounted))
    }
    let Ok(v) = serde_json::from_str::<serde_json::Value>(json) else { return vec![] };
    let mut out = vec![];
    for n in v["blockdevices"].as_array().cloned().unwrap_or_default() {
        if n["type"] != "disk" || mounted(&n) {
            continue;
        }
        let size = n["size"].as_u64().or_else(|| n["size"].as_str().and_then(|s| s.parse().ok())).unwrap_or(0);
        if size < MIN_DISK {
            continue;
        }
        out.push(Disk {
            path: format!("/dev/{}", n["name"].as_str().unwrap_or("?")),
            size,
            model: n["model"].as_str().unwrap_or("").trim().to_string(),
            bus: n["tran"].as_str().unwrap_or("").to_string(),
            serial: n["serial"].as_str().unwrap_or("").trim().to_string(),
            content: content(&n),
        });
    }
    out
}

/// What is on a disk, in words that a person knows.
fn content(disk: &serde_json::Value) -> Vec<String> {
    fn one(n: &serde_json::Value) -> Option<String> {
        let s = |k: &str| n[k].as_str().unwrap_or("").trim().to_string();
        let what = match (s("fstype").as_str(), s("parttypename").as_str()) {
            ("", "") => return None,
            ("BitLocker", _) => "Windows, encrypted with BitLocker".into(),
            ("ntfs", p) if p.contains("recovery") => "Windows recovery".into(),
            ("ntfs", _) => "Windows (ntfs)".into(),
            ("crypto_LUKS", _) => "encrypted Linux (LUKS)".into(),
            ("LVM2_member", _) => "Linux LVM".into(),
            ("vfat", p) if p.contains("EFI") => "EFI start files".into(),
            ("ext4" | "btrfs" | "xfs", _) => format!("Linux ({})", s("fstype")),
            ("", p) => p.into(),
            (f, _) => f.into(),
        };
        let size = n["size"].as_u64().or_else(|| n["size"].as_str().and_then(|s| s.parse().ok())).unwrap_or(0);
        let size = if size < 1_000_000_000 { format!("{} MB", size / 1_000_000) } else { human(size) };
        let label = s("label");
        Some(format!("{size:>8}  {what}{}", if label.is_empty() { String::new() } else { format!("  \"{label}\"") }))
    }
    let parts: Vec<String> = disk["children"].as_array().into_iter().flatten().filter_map(one).collect();
    // A filesystem without partitions, as on some USB sticks.
    if parts.is_empty() { one(disk).into_iter().collect() } else { parts }
}

pub fn list_disks() -> Vec<Disk> {
    Command::new("lsblk")
        .args(["-J", "-b", "-o", "NAME,SIZE,MODEL,TRAN,TYPE,MOUNTPOINTS,SERIAL,FSTYPE,LABEL,PARTTYPENAME"])
        .output()
        .map(|o| parse_disks(&String::from_utf8_lossy(&o.stdout)))
        .unwrap_or_default()
}

pub fn human(b: u64) -> String {
    let g = b as f64 / 1e9;
    if g >= 1000.0 { format!("{:.1} TB", g / 1000.0) } else { format!("{g:.0} GB") }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn disks_skip_live_small_and_partitions() {
        let j = r#"{"blockdevices":[
          {"name":"sda","size":500107862016,"model":"SSD ","tran":"sata","type":"disk","mountpoints":[null],
           "children":[{"name":"sda1","size":1,"type":"part","mountpoints":["/run/live/medium"]}]},
          {"name":"nvme0n1","size":1000204886016,"model":"Micron","tran":"nvme","type":"disk","mountpoints":[null]},
          {"name":"sdc","size":64000000000,"model":"USB stick","tran":"usb","type":"disk","mountpoints":[null],
           "children":[{"name":"sdc1","size":1,"type":"part","mountpoints":["/media/erik/DATA"]}]},
          {"name":"sdb","size":4000000000,"model":"small","tran":"usb","type":"disk","mountpoints":[null]},
          {"name":"loop0","size":900000000000,"type":"loop","mountpoints":[null]}]}"#;
        let d = parse_disks(j);
        assert_eq!(d.len(), 2);
        assert_eq!(d[0].path, "/dev/nvme0n1");
        assert_eq!(d[1].path, "/dev/sdc");
    }

    #[test]
    fn lines_are_shown_as_a_terminal_would() {
        assert_eq!(clean("(Reading database ... \r(Reading database ... 5%\r(Reading database ... 100%\r"), "(Reading database ... 100%");
        assert_eq!(clean("a\tb\x1b[31mred"), "a    b[31mred");
        assert_eq!((clean(""), clean("\r")), (String::new(), String::new()));
    }

    #[test]
    fn says_what_is_on_a_disk() {
        let j = r#"{"blockdevices":[{"name":"sda","size":500107862016,"model":"SSD","tran":"sata","type":"disk","serial":" S1 ","fstype":null,"mountpoints":[null],"children":[
          {"name":"sda1","size":104857600,"type":"part","fstype":"vfat","label":"SYSTEM","parttypename":"EFI System","mountpoints":[null]},
          {"name":"sda2","size":16777216,"type":"part","fstype":null,"label":null,"parttypename":"Microsoft reserved","mountpoints":[null]},
          {"name":"sda3","size":400000000000,"type":"part","fstype":"BitLocker","label":null,"parttypename":"Microsoft basic data","mountpoints":[null]},
          {"name":"sda4","size":99000000000,"type":"part","fstype":"ext4","label":"home","parttypename":"Linux filesystem","mountpoints":[null]}]},
         {"name":"sdb","size":64000000000,"model":"empty","tran":"usb","type":"disk","serial":null,"fstype":null,"mountpoints":[null]}]}"#;
        let d = parse_disks(j);
        assert_eq!(d[0].serial, "S1");
        let c: Vec<&str> = d[0].content.iter().map(|s| s.trim()).collect();
        assert_eq!(c, ["104 MB  EFI start files  \"SYSTEM\"", "16 MB  Microsoft reserved", "400 GB  Windows, encrypted with BitLocker", "99 GB  Linux (ext4)  \"home\""]);
        assert!(d[1].content.is_empty());
    }

    #[test]
    fn nothing_is_erased_before_the_checks_passed() {
        let mut a = App::new(Some(("x".into(), "10G".into())));
        (a.screen, a.confirm) = (Screen::Confirm, "yes".into());
        for (c, say) in [(Check::Running, "wait for the checks"), (Check::Failed, "a check failed")] {
            a.check = c;
            a.next();
            assert!(a.screen == Screen::Confirm && a.error.contains(say) && a.status.is_none(), "{}", a.error);
        }
        // Going back throws the result away.
        (a.check, a.confirm) = (Check::Passed, "yes".into());
        a.back();
        assert!(a.check == Check::Running && a.confirm.is_empty());
    }

    #[test]
    fn after_a_failure_the_answers_stay() {
        let mut a = App::new(Some(("x".into(), "10G".into())));
        a.fields[0] = "alex".into();
        (a.screen, a.status, a.confirm) = (Screen::Done, Some(1), "yes".into());
        a.log.push("error".into());
        a.try_again();
        assert!(a.screen == Screen::User && a.status.is_none() && a.confirm.is_empty() && a.log.is_empty() && a.fields[0] == "alex");
    }

    #[test]
    fn validation() {
        assert!(valid_username("erik").is_ok());
        assert!(valid_username("Erik").is_err());
        assert!(valid_username("1erik").is_err());
        assert!(valid_username("").is_err());
        assert!(valid_hostname("thinkpad-p1").is_ok());
        let h = default_hostname();
        assert!(valid_hostname(&h).is_ok(), "{h}");
        assert!(h.len() == 13 && h.starts_with("tetronos-") && h[9..].chars().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()), "{h}");
        assert!(valid_hostname("bad host").is_err());
    }

    #[test]
    fn password_not_in_args_and_flow() {
        let mut a = App::new(Some(("/x/i.img".into(), "10G".into())));
        a.fields = ["tester".into(), "secret".into(), "secret".into(), "h1".into()];
        a.autologin = true;
        let args = a.engine_args("/run/pw");
        assert!(!args.iter().any(|s| s == "secret"));
        assert!(args.contains(&"--autologin".to_string()));
        assert!(args.windows(2).any(|w| w == ["--target-image", "/x/i.img"]));
        a.fields[2] = "other".into();
        assert!(a.validate_user().is_err());
        assert_eq!(a.confirm_word(), "yes");
    }
}
