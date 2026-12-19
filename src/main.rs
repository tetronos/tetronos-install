// tetronos-install-tui: full screen front end of tetronos-install (spec InstallTui).
mod app;
mod ui;

use app::{App, Screen};
use crossterm::{
    event::{self, Event, KeyCode, KeyEventKind, KeyModifiers},
    execute,
    terminal::{EnterAlternateScreen, LeaveAlternateScreen, disable_raw_mode, enable_raw_mode},
};
use ratatui::{Terminal, backend::CrosstermBackend};
use std::time::Duration;

fn main() -> anyhow::Result<()> {
    let mut image = None;
    let mut it = std::env::args().skip(1);
    let (mut file, mut size) = (None, None);
    while let Some(a) = it.next() {
        match a.as_str() {
            "--image" => file = it.next(),
            "--size" => size = it.next(),
            "--version" => {
                println!("tetronos-install-tui {}", env!("CARGO_PKG_VERSION"));
                return Ok(());
            }
            _ => anyhow::bail!("usage: tetronos-install-tui [--image FILE --size SIZE] | --version"),
        }
    }
    if let (Some(f), Some(s)) = (file, size) {
        image = Some((f, s));
    }
    if unsafe { libc_geteuid() } != 0 {
        anyhow::bail!("must run as root");
    }
    // Keep this program in memory: 1 is everything it has, 2 what comes later.
    // Its file is on the install medium, which may be taken out before the end.
    unsafe { libc_mlockall(1 | 2) };
    let mut app = App::new(image);
    enable_raw_mode()?;
    execute!(std::io::stdout(), EnterAlternateScreen)?;
    let mut term = Terminal::new(CrosstermBackend::new(std::io::stdout()))?;
    let res = run(&mut term, &mut app);
    disable_raw_mode()?;
    execute!(std::io::stdout(), LeaveAlternateScreen)?;
    if res.is_ok() && app.reboot {
        restart();
    }
    res
}

/// Restart, also when the install medium was taken out already. The programs of
/// the live system are on it, so `systemctl` may not start any more, or the
/// shutdown gets stuck. The kernel can restart without any file.
fn restart() {
    println!("Restarting ...");
    let asked = std::process::Command::new("systemctl").arg("reboot").status().is_ok_and(|s| s.success());
    // A normal shutdown ends this program long before that.
    std::thread::sleep(Duration::from_secs(if asked { 40 } else { 1 }));
    // Write everything, then restart: https://docs.kernel.org/admin-guide/sysrq.html
    for key in ["s", "u", "b"] {
        let _ = std::fs::write("/proc/sysrq-trigger", key);
        std::thread::sleep(Duration::from_secs(2));
    }
}

unsafe extern "C" {
    #[link_name = "geteuid"]
    fn libc_geteuid() -> u32;
    #[link_name = "mlockall"]
    fn libc_mlockall(flags: i32) -> i32;
}

fn run(term: &mut Terminal<CrosstermBackend<std::io::Stdout>>, app: &mut App) -> anyhow::Result<()> {
    let mut drawn = None;
    while !app.quit {
        app.poll();
        // Only changes are drawn. A new screen starts from nothing, so that text
        // of other programs on this console does not stay in it.
        if drawn != Some(app.screen) {
            term.clear()?;
            drawn = Some(app.screen);
        }
        term.draw(|f| ui::draw(f, app))?;
        if !event::poll(Duration::from_millis(100))? {
            continue;
        }
        let Event::Key(k) = event::read()? else { continue };
        if k.kind != KeyEventKind::Press {
            continue;
        }
        if k.code == KeyCode::Char('c') && k.modifiers.contains(KeyModifiers::CONTROL) && app.screen != Screen::Install {
            break;
        }
        if k.code == KeyCode::Char('l') && k.modifiers.contains(KeyModifiers::CONTROL) {
            term.clear()?;
            continue;
        }
        key(app, k.code);
    }
    Ok(())
}

fn key(app: &mut App, code: KeyCode) {
    match app.screen {
        Screen::Disk => match code {
            KeyCode::Up if app.disk_sel > 0 => app.disk_sel -= 1,
            KeyCode::Down if app.disk_sel + 1 < app.disks.len() => app.disk_sel += 1,
            KeyCode::Enter => app.next(),
            KeyCode::Esc => app.quit = true,
            _ => {}
        },
        Screen::User => match code {
            KeyCode::Tab | KeyCode::Down => app.field_sel = (app.field_sel + 1) % 4,
            KeyCode::Up => app.field_sel = (app.field_sel + 3) % 4,
            KeyCode::Enter => {
                if app.field_sel < 3 {
                    app.field_sel += 1;
                } else {
                    app.next();
                }
            }
            KeyCode::Esc => app.back(),
            KeyCode::Backspace => {
                app.fields[app.field_sel].pop();
            }
            KeyCode::Char(c) => app.fields[app.field_sel].push(c),
            _ => {}
        },
        Screen::Options => match code {
            KeyCode::Tab | KeyCode::Up | KeyCode::Down => app.opt_sel = 1 - app.opt_sel,
            KeyCode::Char(' ') if app.opt_sel == 0 => app.autologin = !app.autologin,
            KeyCode::Char(c) if app.opt_sel == 1 => app.invite.push(c),
            KeyCode::Backspace if app.opt_sel == 1 => {
                app.invite.pop();
            }
            KeyCode::Enter => app.next(),
            KeyCode::Esc => app.back(),
            _ => {}
        },
        Screen::Confirm => match code {
            KeyCode::Enter => app.next(),
            KeyCode::Esc => app.back(),
            KeyCode::Backspace => {
                app.confirm.pop();
            }
            KeyCode::Char(c) => app.confirm.push(c),
            _ => {}
        },
        Screen::Install => {}
        Screen::Done => match code {
            KeyCode::Char('r') if app.status == Some(0) => {
                app.reboot = true;
                app.quit = true;
            }
            KeyCode::Char('t') if app.status != Some(0) => app.try_again(),
            KeyCode::Char('q') => app.quit = true,
            _ => {}
        },
    }
}
