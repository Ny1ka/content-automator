//! Where the one panel is: on Resolve's edge, or a window of its own (ADR 0041). Pure state, no windows:
//! `Shell::see` takes what's on screen and says how the panel should look; `attach.rs` carries it out.

use std::path::Path;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};

use crate::follow::{attached_frame, loose_frame, restore_frame, tab_frame, Rect, Target};

pub const PANEL_WIDTH: f64 = 380.0;
pub const FREE_SIZE: (f64, f64) = (420.0, 560.0);
/// Resolve opened while someone was typing in the free window: attach this long after the last key.
pub const TYPING_PAUSE: Duration = Duration::from_secs(3);
/// Resolve's window can go away for a moment (switching projects) without Resolve closing.
pub const GONE_AFTER: Duration = Duration::from_millis(1500);

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Free,
    Attached,
}

/// How the panel's window should be right now.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Look {
    Hidden,
    /// Its own round window. `None`: the panel is free already and stays where the user put it.
    Free(Option<Rect>),
    Panel(Rect),
    Tab(Rect),
}

/// Remembered between launches, in `window.json` next to the engine's own files.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Saved {
    pub width: f64,
    pub minimized: bool,
    pub free: Option<(f64, f64, f64, f64)>,
}

impl Default for Saved {
    fn default() -> Self {
        Saved {
            width: PANEL_WIDTH,
            minimized: false,
            free: None,
        }
    }
}

impl Saved {
    pub fn read(path: &Path) -> Self {
        std::fs::read_to_string(path)
            .ok()
            .and_then(|t| serde_json::from_str::<Saved>(&t).ok())
            .filter(|s| s.width.is_finite())
            .unwrap_or_default()
    }

    pub fn write(&self, path: &Path) -> std::io::Result<()> {
        let tmp = path.with_extension("tmp");
        std::fs::write(&tmp, serde_json::to_vec(self)?)?;
        std::fs::rename(tmp, path)
    }
}

pub struct Shell {
    pub mode: Mode,
    pub saved: Saved,
    pub target: Option<Target>,
    /// The free window is up (it can be closed, like any window).
    pub open: bool,
    typed_at: Option<Instant>,
    gone_since: Option<Instant>,
}

impl Shell {
    pub fn new(saved: Saved) -> Self {
        Shell {
            mode: Mode::Free,
            saved,
            target: None,
            open: false,
            typed_at: None,
            gone_since: None,
        }
    }

    pub fn typed(&mut self, now: Instant) {
        self.typed_at = Some(now);
    }

    /// The message was sent: nothing left to interrupt.
    pub fn sent(&mut self) {
        self.typed_at = None;
    }

    fn typing(&self, now: Instant) -> bool {
        self.typed_at
            .is_some_and(|t| now.duration_since(t) < TYPING_PAUSE)
    }

    pub fn free_frame(&self, screens: &[Rect]) -> Rect {
        restore_frame(
            self.saved.free.map(|(x, y, w, h)| Rect { x, y, w, h }),
            screens,
        )
    }

    /// The icon was clicked, a notification opened, or the app was launched again: bring the panel up.
    pub fn open(&mut self) {
        match self.mode {
            Mode::Free => self.open = true,
            Mode::Attached => self.saved.minimized = false,
        }
    }

    /// What's on screen now -> how the panel should look. `alive`: the process behind the last window still
    /// runs. `screen`: the usable area of the display the panel is on, for coming loose.
    pub fn see(&mut self, seen: Option<Target>, alive: bool, screen: Rect, now: Instant) -> Look {
        if let Some(target) = seen {
            self.gone_since = None;
            if self.mode == Mode::Free && self.open && self.typing(now) {
                return Look::Free(None);
            }
            self.mode = Mode::Attached;
            self.target = Some(target);
            return if !target.on_screen {
                Look::Hidden // minimized, hidden, or on another desktop: the panel goes with it
            } else if self.saved.minimized {
                Look::Tab(tab_frame(target.frame))
            } else {
                Look::Panel(attached_frame(target.frame, self.saved.width))
            };
        }
        if self.mode == Mode::Attached {
            let since = *self.gone_since.get_or_insert(now);
            if alive && now.duration_since(since) < GONE_AFTER {
                return Look::Hidden;
            }
            self.mode = Mode::Free;
            self.gone_since = None;
            // Minimized to the edge: stay out of the way; the menu-bar icon opens it.
            self.open = !self.saved.minimized;
            if let Some(last) = self.target.take() {
                let size = self.saved.free.map_or(FREE_SIZE, |(_, _, w, h)| (w, h));
                let f = loose_frame(attached_frame(last.frame, self.saved.width), size, screen);
                self.saved.free = Some((f.x, f.y, f.w, f.h));
                if self.open {
                    return Look::Free(Some(f));
                }
            }
        }
        if self.open {
            Look::Free(None)
        } else {
            Look::Hidden
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: Rect = Rect {
        x: 0.0,
        y: 25.0,
        w: 1728.0,
        h: 1092.0,
    };

    fn target(on_screen: bool) -> Target {
        Target {
            window: 7,
            pid: 9,
            frame: Rect {
                x: 100.0,
                y: 40.0,
                w: 1400.0,
                h: 900.0,
            },
            on_screen,
        }
    }

    fn at(start: Instant, ms: u64) -> Instant {
        start + Duration::from_millis(ms)
    }

    #[test]
    fn resolve_opening_attaches_the_panel_and_minimizing_leaves_the_tab() {
        let now = Instant::now();
        let mut s = Shell::new(Saved::default());
        assert_eq!(s.see(None, false, SCREEN, now), Look::Hidden);
        let Look::Panel(f) = s.see(Some(target(true)), true, SCREEN, now) else {
            panic!("not attached")
        };
        assert_eq!((f.x, f.y, f.w, f.h), (1120.0, 40.0, 380.0, 900.0));
        s.saved.minimized = true;
        assert!(matches!(
            s.see(Some(target(true)), true, SCREEN, now),
            Look::Tab(_)
        ));
        s.open(); // the menu-bar icon, or Resolve's Workspace menu
        assert!(matches!(
            s.see(Some(target(true)), true, SCREEN, now),
            Look::Panel(_)
        ));
    }

    #[test]
    fn it_hides_with_resolve() {
        let now = Instant::now();
        let mut s = Shell::new(Saved::default());
        s.see(Some(target(true)), true, SCREEN, now);
        assert_eq!(s.see(Some(target(false)), true, SCREEN, now), Look::Hidden);
        assert_eq!(s.mode, Mode::Attached);
    }

    #[test]
    fn it_waits_for_a_pause_in_typing_before_attaching() {
        let start = Instant::now();
        let mut s = Shell::new(Saved::default());
        s.open();
        s.typed(start);
        assert_eq!(
            s.see(Some(target(true)), true, SCREEN, at(start, 2900)),
            Look::Free(None)
        );
        assert_eq!(s.mode, Mode::Free);
        assert!(matches!(
            s.see(Some(target(true)), true, SCREEN, at(start, 3100)),
            Look::Panel(_)
        ));

        let mut s = Shell::new(Saved::default());
        s.open();
        s.typed(start);
        s.sent();
        assert!(matches!(
            s.see(Some(target(true)), true, SCREEN, at(start, 10)),
            Look::Panel(_)
        ));
    }

    #[test]
    fn resolve_closing_leaves_the_panel_loose_where_it_was() {
        let now = Instant::now();
        let mut s = Shell::new(Saved::default());
        s.see(Some(target(true)), true, SCREEN, now);
        let Look::Free(Some(f)) = s.see(None, false, SCREEN, now) else {
            panic!("still attached")
        };
        assert_eq!((f.w, f.h), FREE_SIZE);
        assert!(f.x + f.w <= 1500.0 && f.x > 900.0);
        assert_eq!(s.see(None, false, SCREEN, now), Look::Free(None)); // and it's left alone after that
    }

    #[test]
    fn a_window_gone_for_a_moment_is_not_resolve_closing() {
        let start = Instant::now();
        let mut s = Shell::new(Saved::default());
        s.see(Some(target(true)), true, SCREEN, start);
        assert_eq!(s.see(None, true, SCREEN, at(start, 10)), Look::Hidden);
        assert_eq!(s.see(None, true, SCREEN, at(start, 1000)), Look::Hidden);
        assert!(matches!(
            s.see(Some(target(true)), true, SCREEN, at(start, 1200)),
            Look::Panel(_)
        ));
        s.see(None, true, SCREEN, at(start, 2000));
        assert!(matches!(
            s.see(None, true, SCREEN, at(start, 3600)),
            Look::Free(Some(_))
        ));
    }

    #[test]
    fn a_minimized_panel_stays_away_when_resolve_closes() {
        let now = Instant::now();
        let mut s = Shell::new(Saved {
            minimized: true,
            ..Saved::default()
        });
        s.see(Some(target(true)), true, SCREEN, now);
        assert_eq!(s.see(None, false, SCREEN, now), Look::Hidden);
        s.open();
        assert_eq!(s.see(None, false, SCREEN, now), Look::Free(None));
    }

    #[test]
    fn what_is_remembered_survives_a_restart_and_a_broken_file() {
        let dir = std::env::temp_dir().join(format!("ca-shell-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("window.json");
        let saved = Saved {
            width: 444.0,
            minimized: true,
            free: Some((1.0, 2.0, 430.0, 600.0)),
        };
        saved.write(&path).unwrap();
        assert_eq!(Saved::read(&path), saved);
        std::fs::write(&path, "{nope").unwrap();
        assert_eq!(Saved::read(&path), Saved::default());
        std::fs::write(&path, r#"{"minimized": true}"#).unwrap();
        assert_eq!(Saved::read(&path).width, PANEL_WIDTH);
        std::fs::remove_dir_all(dir).unwrap();
    }
}
