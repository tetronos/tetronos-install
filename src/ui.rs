// Rendering. 16 colors only, keyboard only.
use crate::app::{App, FIELDS, Screen, human, Check};
use ratatui::{
    Frame,
    layout::{Constraint, Layout},
    style::{Color, Modifier, Style},
    text::{Line, Span},
    widgets::{Block, Borders, Paragraph, Wrap},
};

fn sel(on: bool) -> Style {
    if on { Style::default().fg(Color::Black).bg(Color::Cyan) } else { Style::default() }
}

pub fn draw(f: &mut Frame, a: &App) {
    let area = f.area();
    let [head, body, foot] = Layout::vertical([Constraint::Length(1), Constraint::Min(3), Constraint::Length(2)]).areas(area);
    let title = match a.screen {
        Screen::Disk => "1/5 Disk",
        Screen::User => "2/5 You",
        Screen::Options => "3/5 Options",
        Screen::Confirm => "4/5 Check and confirm",
        Screen::Install => "5/5 Installing",
        Screen::Done => "Done",
    };
    f.render_widget(
        Paragraph::new(Span::styled(format!(" TetronOS installer  {title}"), Style::default().add_modifier(Modifier::BOLD).fg(Color::Green))),
        head,
    );
    let mut lines: Vec<Line> = vec![];
    match a.screen {
        Screen::Disk => {
            lines.push(Line::from("Select the disk to ERASE and install on:"));
            lines.push(Line::from(""));
            if a.disks.is_empty() {
                lines.push(Line::from("No usable disk found (whole disks of 8 GiB or more, other than the live medium)."));
            }
            for (i, d) in a.disks.iter().enumerate() {
                lines.push(Line::from(Span::styled(
                    format!(" {} {:>8}  {:<5} {} ", d.path, human(d.size), d.bus, d.model),
                    sel(i == a.disk_sel),
                )));
                let on = if d.content.is_empty() { "empty".into() } else { format!("{} partition{}: {}", d.content.len(), if d.content.len() == 1 { "" } else { "s" }, summary(&d.content)) };
                lines.push(Line::from(Span::styled(format!("     {on}"), Style::default().fg(Color::DarkGray))));
            }
        }
        Screen::User => {
            for (i, name) in FIELDS.iter().enumerate() {
                let v = if i == 1 || i == 2 { "*".repeat(a.fields[i].len()) } else { a.fields[i].clone() };
                let cur = if i == a.field_sel { "_" } else { "" };
                lines.push(Line::from(vec![
                    Span::raw(format!("{name:<16}")),
                    Span::styled(format!(" {v}{cur} "), sel(i == a.field_sel)),
                ]));
            }
        }
        Screen::Options => {
            lines.push(Line::from(vec![
                Span::raw("Autologin on tty3   "),
                Span::styled(if a.autologin { " [x] " } else { " [ ] " }, sel(a.opt_sel == 0)),
                Span::raw("  (space toggles)"),
            ]));
            lines.push(Line::from(vec![
                Span::raw("tetron invite file  "),
                Span::styled(format!(" {}{} ", a.invite, if a.opt_sel == 1 { "_" } else { "" }), sel(a.opt_sel == 1)),
                Span::raw("  (optional path)"),
            ]));
        }
        Screen::Confirm => {
            let bad = Style::default().fg(Color::Red).add_modifier(Modifier::BOLD);
            match &a.image {
                Some((f, s)) => lines.push(Line::from(format!("Target     image {f} ({s})"))),
                None => {
                    let d = &a.disks[a.disk_sel];
                    lines.push(Line::from(Span::styled(format!("ALL OF THIS IS ERASED: {}  {}  {}  {}", d.path, human(d.size), d.bus, d.model), bad)));
                    let shown = d.content.iter().take(8).cloned().chain((d.content.len() > 8).then(|| format!("          and {} more", d.content.len() - 8)));
                    lines.extend(shown.map(Line::from));
                    if d.content.is_empty() {
                        lines.push(Line::from("          nothing, the disk is empty"));
                    }
                    lines.push(Line::from(""));
                }
            }
            lines.push(Line::from(format!("User       {}", a.fields[0])));
            lines.push(Line::from(format!("Hostname   {}", a.fields[3])));
            lines.push(Line::from(format!("Autologin  {}", if a.autologin { "on" } else { "off" })));
            lines.push(Line::from(format!("Invite     {}", if a.invite.is_empty() { "none" } else { &a.invite })));
            lines.push(Line::from(""));
            lines.push(Line::from("Checks"));
            for l in &a.check_log {
                let style = if l.starts_with("warning:") { Style::default().fg(Color::Yellow) } else if l.starts_with("tetronos-install:") { bad } else { Style::default() };
                lines.push(Line::from(Span::styled(format!("  {}", l.trim_start_matches("tetronos-install: ")), style)));
            }
            lines.push(Line::from(""));
            match a.check {
                Check::Running => lines.push(Line::from("Checking, nothing is written ...")),
                Check::Failed => lines.push(Line::from(Span::styled("This can not be installed. Nothing was changed on the disk.", bad))),
                Check::Passed => lines.push(Line::from(vec![
                    Span::raw(format!("Type {} to ERASE the disk and install: ", a.confirm_word())),
                    Span::styled(format!(" {}_ ", a.confirm), sel(true)),
                ])),
            }
        }
        Screen::Install => {
            for s in &a.steps {
                lines.push(Line::from(format!("  ok  {s}")));
            }
            lines.push(Line::from(""));
            let room = body.height.saturating_sub(a.steps.len() as u16 + 3) as usize;
            for l in a.log.iter().rev().take(room).collect::<Vec<_>>().into_iter().rev() {
                lines.push(Line::from(Span::styled(l.clone(), Style::default().fg(Color::DarkGray))));
            }
        }
        Screen::Done => {
            match a.status {
                Some(0) => {
                    lines.push(Line::from(Span::styled("TetronOS is installed.", Style::default().fg(Color::Green).add_modifier(Modifier::BOLD))));
                    lines.push(Line::from(""));
                    lines.push(Line::from("1. Press r to restart."));
                    lines.push(Line::from("2. Take out the USB stick or CD when the screen goes dark."));
                    lines.push(Line::from(format!("3. Log in as {} on the new system.", a.fields[0])));
                    lines.push(Line::from(""));
                    lines.push(Line::from("If this menu comes again, the computer started from the stick: take it out and restart."));
                }
                c => {
                    lines.push(Line::from(Span::styled(format!("Install failed (exit {}). Last output:", c.unwrap_or(-1)), Style::default().fg(Color::Red))));
                    for l in a.log.iter().rev().take(12).collect::<Vec<_>>().into_iter().rev() {
                        lines.push(Line::from(l.clone()));
                    }
                    lines.push(Line::from(""));
                    lines.push(Line::from(format!("All messages are in {}. After q, log in on Ctrl+Alt+F1 to read them.", crate::app::LOG)));
                }
            }
        }
    }
    f.render_widget(Paragraph::new(lines).block(Block::default().borders(Borders::ALL)).wrap(Wrap { trim: false }), body);
    let keys = match a.screen {
        Screen::Disk => "Up/Down select  Enter next  Esc quit",
        Screen::User => "Tab/Up/Down field  Enter next  Esc back",
        Screen::Options => "Tab switch  Space toggle  Enter next  Esc back",
        Screen::Confirm if a.check == Check::Passed => "Enter erase and install  Esc back",
        Screen::Confirm => "Esc back",
        Screen::Install => "Installing, please wait",
        Screen::Done if a.status == Some(0) => "r restart  q back to the live system",
        Screen::Done => "t try again  q back to the live system",
    };
    let err = Span::styled(a.error.clone(), Style::default().fg(Color::Red));
    f.render_widget(Paragraph::new(vec![Line::from(err), Line::from(keys)]), foot);
    
}

/// The systems on a disk in a few words. The details are on the Confirm screen.
fn summary(content: &[String]) -> String {
    let has = |w: &str| content.iter().any(|c| c.contains(w));
    let names: Vec<&str> = [("Windows", "Windows"), ("Linux", "Linux"), ("LUKS", "encrypted")].iter().filter(|(w, _)| has(w)).map(|(_, n)| *n).collect();
    if names.is_empty() { "data".into() } else { names.join(", ") }
}
