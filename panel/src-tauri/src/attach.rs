//! Carries out what `shell.rs` decides: one window that is either on Resolve's edge or free (ADR 0041).
//! A thread watches Resolve's window; every AppKit call hops to the main thread.

use std::cell::RefCell;
use std::path::PathBuf;
use std::sync::mpsc::{channel, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use objc2::rc::Retained;
use objc2::MainThreadMarker;
use objc2_app_kit::{NSVisualEffectView, NSWindow};
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager, WebviewWindow};

use crate::follow::{self, Pace, Rect, Target, Win};
use crate::native::{self, Chrome};
use crate::shell::{Look, Mode, Saved, Shell};
use crate::PANEL;

/// How often to look at every window (a new main window, a dialog under the panel, the order).
const FULL_SCAN: Duration = Duration::from_millis(500);
/// Mouse events come faster than the screen draws.
const SOONEST: Duration = Duration::from_millis(7);
/// `dur-base` in design/system-v2/tokens.json.
const SLIDE: Duration = Duration::from_millis(240);
const FRAME: Duration = Duration::from_millis(8);

thread_local! {
    static GLASS: RefCell<Option<Retained<NSVisualEffectView>>> = const { RefCell::new(None) };
}

#[derive(Clone)]
pub struct Panel {
    shell: Arc<Mutex<Shell>>,
    wake: Sender<()>,
    /// Someone asked for the panel (the icon, a launch): give it the keyboard when it shows.
    wanted: Arc<Mutex<bool>>,
}

impl Panel {
    /// Take over the (hidden) panel window. `file`: where the place and size are remembered.
    pub fn start(app: &AppHandle, win: &WebviewWindow, file: PathBuf) -> tauri::Result<Self> {
        let (wake, woken) = channel();
        let mtm = MainThreadMarker::new().expect("setup runs on the main thread");
        if let Some(w) = ns_window(win) {
            let glass = native::add_glass(&w, mtm);
            GLASS.with(|g| *g.borrow_mut() = glass);
        }
        native::wake_on_changes(&wake);
        let panel = Panel {
            shell: Arc::new(Mutex::new(Shell::new(Saved::read(&file)))),
            wake,
            wanted: Arc::new(Mutex::new(false)),
        };
        let follower = Follower {
            app: app.clone(),
            panel: panel.clone(),
            file,
            now: Now::Hidden,
            screens: native::screens(mtm),
            displays: native::displays(mtm),
            front: None,
            dialog: false,
            scanned: None,
            told: Value::Null,
            written: None,
        };
        std::thread::Builder::new()
            .name("follow".into())
            .spawn(move || follower.run(&woken))?;
        Ok(panel)
    }

    fn change<T>(&self, f: impl FnOnce(&mut Shell) -> T) -> T {
        let out = f(&mut self.shell.lock().unwrap());
        let _ = self.wake.send(());
        out
    }

    pub fn open(&self) {
        *self.wanted.lock().unwrap() = true;
        let resolve = self.change(|s| {
            s.open();
            s.target.filter(|_| s.mode == Mode::Attached)
        });
        if let Some(t) = resolve {
            native::activate_app(t.pid); // the panel lives on Resolve's window: bring that up, covered or hidden
        }
    }

    /// The window's close button or Cmd+W: gone until the icon is clicked. Work goes on.
    pub fn close(&self) {
        self.change(|s| match s.mode {
            Mode::Free => s.open = false,
            Mode::Attached => s.saved.minimized = true,
        });
    }

    pub fn minimize(&self, on: bool) {
        if !on {
            *self.wanted.lock().unwrap() = true;
        }
        self.change(|s| s.saved.minimized = on);
    }

    pub fn set_width(&self, width: f64) {
        if width.is_finite() {
            self.change(|s| s.saved.width = width.clamp(follow::PANEL_MIN, follow::PANEL_MAX));
        }
    }

    pub fn typing(&self, on: bool) {
        self.change(|s| {
            if on {
                s.typed(Instant::now())
            } else {
                s.sent()
            }
        });
    }

    pub fn state(&self) -> Value {
        describe(&self.shell.lock().unwrap())
    }
}

fn describe(s: &Shell) -> Value {
    json!({
        "mode": s.mode,
        "minimized": s.mode == Mode::Attached && s.saved.minimized,
        "width": s.saved.width,
    })
}

fn ns_window(win: &WebviewWindow) -> Option<Retained<NSWindow>> {
    // Tauri hands out the window it owns; keep our own reference while we use it.
    unsafe { Retained::retain(win.ns_window().ok()?.cast::<NSWindow>()) }
}

/// What the window looks like at the moment.
#[derive(Clone, Copy, PartialEq)]
enum Now {
    Hidden,
    Free,
    Panel(Rect),
    Tab(Rect),
}

struct Follower {
    app: AppHandle,
    panel: Panel,
    file: PathBuf,
    now: Now,
    screens: Vec<Rect>,
    /// The displays whole, menu bar and Dock included: Resolve can cover all of one.
    displays: Vec<Rect>,
    front: Option<bool>,
    /// One of Resolve's dialogs is where the panel is (seen at the last full look).
    dialog: bool,
    scanned: Option<Instant>,
    told: Value,
    written: Option<Saved>,
}

impl Follower {
    fn run(mut self, woken: &Receiver<()>) {
        let mut pace = Pace::default();
        loop {
            let started = Instant::now();
            let target = self.tick(started);
            let wait = pace.next(target.map(|t| t.frame), Instant::now());
            // Nothing on screen to follow: a mouse moving elsewhere isn't worth looking at every window for.
            let soonest = if target.is_some_and(|t| t.on_screen) {
                SOONEST
            } else {
                Duration::from_millis(200)
            };
            match woken.recv_timeout(wait) {
                Ok(()) => {
                    if let Some(rest) = soonest.checked_sub(started.elapsed()) {
                        std::thread::sleep(rest);
                    }
                    while woken.try_recv().is_ok() {}
                }
                Err(RecvTimeoutError::Timeout) => {}
                Err(RecvTimeoutError::Disconnected) => return,
            }
        }
    }

    fn tick(&mut self, now: Instant) -> Option<Target> {
        let last = self.panel.shell.lock().unwrap().target;
        let mut full = self
            .scanned
            .is_none_or(|t| now.duration_since(t) >= FULL_SCAN);
        let mut seen = None;
        if let (Some(t), false) = (last, full) {
            seen = follow::window(t.window).map(|w| as_target(&w));
            full = seen.is_none();
        }
        if full {
            self.scanned = Some(now);
            let wins = follow::list_windows();
            let owners = follow::owners();
            let owners: Vec<&str> = owners.iter().map(String::as_str).collect();
            seen = follow::choose(&wins, &owners, last.map(|t| t.window));
            self.dialog = match (seen, self.now) {
                (Some(t), Now::Panel(at) | Now::Tab(at)) => {
                    wins.iter().any(|w| on_top_of(w, &t, at))
                }
                _ => false,
            };
            (self.screens, self.displays) = self
                .on_main(|_, mtm| (native::screens(mtm), native::displays(mtm)))
                .unwrap_or_default();
        }
        if self.now == Now::Free {
            // Where the user put it, for next time and for when Resolve closes again.
            if let Some(f) = self.on_main(native::frame) {
                self.panel.shell.lock().unwrap().saved.free = Some((f.x, f.y, f.w, f.h));
            }
        }
        // What the panel sits on is the part of Resolve's window that can be seen.
        let seen_part = seen.map(|t| Target {
            frame: follow::on_displays(t.frame, &self.displays),
            ..t
        });
        let alive = last.is_some_and(|t| crate::host::alive(i64::from(t.pid)));
        let screen = self.screen_of(last);
        let look = self
            .panel
            .shell
            .lock()
            .unwrap()
            .see(seen_part, alive, screen, now);
        self.carry_out(look);
        if let (Some(t), Now::Panel(_) | Now::Tab(_)) = (seen, self.now) {
            self.stack(&t, full);
        }
        self.remember();
        seen
    }

    fn screen_of(&self, target: Option<Target>) -> Rect {
        let first = self.screens.first().copied().unwrap_or(Rect {
            x: 0.0,
            y: 0.0,
            w: 1280.0,
            h: 720.0,
        });
        let Some(t) = target else { return first };
        let x = t.frame.x + t.frame.w - 100.0;
        let y = t.frame.y + t.frame.h / 2.0;
        self.screens
            .iter()
            .copied()
            .find(|s| x >= s.x && x < s.x + s.w && y >= s.y && y < s.y + s.h)
            .unwrap_or(first)
    }

    fn carry_out(&mut self, look: Look) {
        let was = self.now;
        match look {
            Look::Hidden => {
                self.tell();
                if was != Now::Hidden {
                    self.on_main(|w, _| native::hide(w));
                    self.now = Now::Hidden;
                }
            }
            Look::Free(at) => {
                let wanted = std::mem::take(&mut *self.panel.wanted.lock().unwrap());
                if was == Now::Free {
                    if wanted {
                        self.on_main(|w, _| native::show_free(w, true));
                    }
                    return;
                }
                let to = at
                    .unwrap_or_else(|| self.panel.shell.lock().unwrap().free_frame(&self.screens));
                self.tell();
                self.dress(Chrome::Free);
                match was {
                    Now::Panel(from) => self.slide(from, to, SLIDE),
                    _ => self.place(to),
                }
                self.on_main(move |w, _| native::show_free(w, wanted));
                self.now = Now::Free;
            }
            Look::Panel(to) => {
                let wanted = std::mem::take(&mut *self.panel.wanted.lock().unwrap());
                match was {
                    Now::Panel(at) if at == to => {
                        if wanted {
                            self.on_main(|w, _| native::focus(w));
                        }
                        return;
                    }
                    Now::Panel(_) => self.place(to), // following: no easing, it has to keep up
                    Now::Free => {
                        let from = self.on_main(native::frame).unwrap_or(to);
                        self.tell();
                        self.dress(Chrome::Panel);
                        self.slide(from, to, SLIDE);
                    }
                    Now::Hidden => {
                        self.tell();
                        self.dress(Chrome::Panel);
                        self.place(to);
                    }
                    Now::Tab(at) => {
                        self.slide(at, edge(at), SLIDE / 2);
                        self.dress(Chrome::Panel);
                        self.place(edge(to));
                        self.tell();
                        self.slide(edge(to), to, SLIDE);
                    }
                }
                self.now = Now::Panel(to);
                self.front = None;
                if wanted {
                    self.on_main(|w, _| native::focus(w));
                }
            }
            Look::Tab(to) => {
                match was {
                    Now::Tab(at) if at == to => return,
                    Now::Tab(_) => self.place(to),
                    Now::Panel(at) => {
                        self.slide(at, edge(at), SLIDE);
                        self.tell();
                        self.dress(Chrome::Tab);
                        self.place(edge(to));
                        self.slide(edge(to), to, SLIDE / 2);
                    }
                    _ => {
                        self.tell();
                        self.dress(Chrome::Tab);
                        self.place(to);
                    }
                }
                self.now = Now::Tab(to);
                self.front = None;
            }
        }
    }

    /// Above Resolve's window, and behind whatever is in front of Resolve.
    fn stack(&mut self, target: &Target, full: bool) {
        let (pid, window) = (target.pid, target.window);
        let own = i32::try_from(std::process::id()).unwrap_or(-1);
        let front = self
            .on_main(move |_, _| native::front_pid())
            .flatten()
            .is_some_and(|p| p == pid || p == own)
            && !self.dialog;
        if self.front != Some(front) || (full && !front) {
            self.on_main(move |w, _| native::place_above(w, window, front));
            self.front = Some(front);
        }
    }

    fn dress(&self, chrome: Chrome) {
        self.on_main(move |w, _| GLASS.with(|g| native::dress(w, g.borrow().as_deref(), chrome)));
    }

    fn place(&self, to: Rect) {
        self.on_main(move |w, mtm| native::set_frame(w, to, mtm));
    }

    fn slide(&self, from: Rect, to: Rect, time: Duration) {
        if !self.on_main(|_, _| native::reduce_motion()).unwrap_or(true) {
            let start = Instant::now();
            while start.elapsed() < time {
                let left = 1.0 - start.elapsed().as_secs_f64() / time.as_secs_f64();
                let t = 1.0 - left.powi(3); // ease-out
                let mix = |a: f64, b: f64| a + (b - a) * t;
                self.place(Rect {
                    x: mix(from.x, to.x),
                    y: mix(from.y, to.y),
                    w: mix(from.w, to.w),
                    h: mix(from.h, to.h),
                });
                std::thread::sleep(FRAME);
            }
        }
        self.place(to);
    }

    /// Tell the page which look it's in, once per change.
    fn tell(&mut self) {
        let state = self.panel.state();
        if state != self.told {
            let _ = self.app.emit_to(PANEL, "ca-shell", &state);
            self.told = state;
        }
    }

    fn remember(&mut self) {
        let saved = self.panel.shell.lock().unwrap().saved;
        // Not on every frame of a drag: only when it has stopped changing (or at the next full look).
        if self.written != Some(saved) && self.scanned.is_some_and(|t| t.elapsed() < FRAME) {
            if let Some(dir) = self.file.parent() {
                let _ = std::fs::create_dir_all(dir);
            }
            if saved.write(&self.file).is_ok() {
                self.written = Some(saved);
            }
        }
    }

    /// Run on the main thread and wait for it. `None` while the app is quitting.
    fn on_main<T: Send + 'static>(
        &self,
        f: impl FnOnce(&NSWindow, MainThreadMarker) -> T + Send + 'static,
    ) -> Option<T> {
        let (tx, rx) = channel();
        let app = self.app.clone();
        self.app
            .run_on_main_thread(move || {
                let mtm = MainThreadMarker::new().expect("run_on_main_thread");
                if let Some(w) = app.get_webview_window(PANEL).and_then(|w| ns_window(&w)) {
                    let _ = tx.send(f(&w, mtm));
                }
            })
            .ok()?;
        rx.recv_timeout(Duration::from_secs(5)).ok()
    }
}

/// The same place squeezed onto its right edge: sliding there and back looks like going behind the edge.
fn edge(r: Rect) -> Rect {
    Rect {
        x: r.x + r.w - 1.0,
        w: 1.0,
        ..r
    }
}

fn as_target(w: &Win) -> Target {
    Target {
        window: w.window,
        pid: w.pid,
        frame: w.frame,
        on_screen: w.on_screen,
    }
}

/// One of Resolve's own windows (a dialog) where the panel is: it must stay in front of the panel.
fn on_top_of(w: &Win, target: &Target, panel: Rect) -> bool {
    w.pid == target.pid
        && w.window != target.window
        && w.on_screen
        && w.layer == 0
        && w.alpha > 0.0
        && w.frame.w > 60.0
        && w.frame.h > 60.0
        && w.frame.x < panel.x + panel.w
        && w.frame.x + w.frame.w > panel.x
        && w.frame.y < panel.y + panel.h
        && w.frame.y + w.frame.h > panel.y
}
