//! Window discovery and geometry for the panel that follows Resolve.

use std::time::{Duration, Instant};

/// Global points with the origin at the top-left of the primary display.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

impl Rect {
    fn right(self) -> f64 {
        self.x + self.w
    }

    fn bottom(self) -> f64 {
        self.y + self.h
    }

    fn area(self) -> f64 {
        self.w * self.h
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Target {
    pub window: u32,
    pub pid: i32,
    pub frame: Rect,
    pub on_screen: bool,
}

pub const OWNERS: &[&str] = &["DaVinci Resolve", "Resolve"];

/// Raw facts of one window-list entry.
pub struct Win {
    pub window: u32,
    pub pid: i32,
    pub owner: String,
    pub layer: i64,
    pub alpha: f64,
    pub frame: Rect,
    pub on_screen: bool,
}

/// Choose the largest qualifying window in the winning visibility tier, keeping
/// a preferred window in that tier if its area is at least half the winner's.
pub fn choose(wins: &[Win], owners: &[&str], prefer: Option<u32>) -> Option<Target> {
    let mut best: Option<&Win> = None;
    let mut preferred = None;
    for win in wins.iter().filter(|win| {
        owners.contains(&win.owner.as_str())
            && win.layer == 0
            && win.alpha > 0.0
            && win.frame.w >= 640.0
            && win.frame.h >= 400.0
    }) {
        if best.is_none_or(|current| {
            win.on_screen && !current.on_screen
                || win.on_screen == current.on_screen && win.frame.area() > current.frame.area()
        }) {
            best = Some(win);
        }
        if prefer == Some(win.window) {
            preferred = Some(win);
        }
    }
    let best = best?;
    let win = preferred
        .filter(|win| {
            win.on_screen == best.on_screen && win.frame.area() >= best.frame.area() / 2.0
        })
        .unwrap_or(best);
    Some(Target {
        window: win.window,
        pid: win.pid,
        frame: win.frame,
        on_screen: win.on_screen,
    })
}

#[cfg(target_os = "macos")]
pub use macos::{list_windows, window};

#[cfg(target_os = "macos")]
mod macos {
    use super::{Rect, Win};
    use core_foundation::array::CFArray;
    use core_foundation::base::{CFType, ItemRef, TCFType};
    use core_foundation::boolean::CFBoolean;
    use core_foundation::dictionary::CFDictionary;
    use core_foundation::number::CFNumber;
    use core_foundation::string::{CFString, CFStringRef};
    use core_foundation::ConcreteCFType;
    use core_graphics::geometry::CGRect;
    use core_graphics::window::{
        copy_window_info, create_description_from_array, kCGNullWindowID, kCGWindowAlpha,
        kCGWindowBounds, kCGWindowIsOnscreen, kCGWindowLayer, kCGWindowListExcludeDesktopElements,
        kCGWindowListOptionAll, kCGWindowNumber, kCGWindowOwnerName, kCGWindowOwnerPID,
    };

    type Description = CFDictionary<CFString, CFType>;

    fn read(dict: &Description) -> Option<Win> {
        // These keys are CFString constants exported by Core Graphics.
        unsafe {
            let bounds = field::<CFDictionary>(dict, kCGWindowBounds)?;
            let frame = CGRect::from_dict_representation(&bounds)?;
            // Core Graphics can omit this key when the window is off-screen.
            let on_screen = match value(dict, kCGWindowIsOnscreen) {
                Some(value) => value.downcast::<CFBoolean>()?.into(),
                None => false,
            };
            Some(Win {
                window: u32::try_from(field::<CFNumber>(dict, kCGWindowNumber)?.to_i64()?).ok()?,
                pid: field::<CFNumber>(dict, kCGWindowOwnerPID)?.to_i32()?,
                owner: field::<CFString>(dict, kCGWindowOwnerName)?.to_string(),
                layer: field::<CFNumber>(dict, kCGWindowLayer)?.to_i64()?,
                alpha: field::<CFNumber>(dict, kCGWindowAlpha)?.to_f64()?,
                frame: Rect {
                    x: frame.origin.x,
                    y: frame.origin.y,
                    w: frame.size.width,
                    h: frame.size.height,
                },
                on_screen,
            })
        }
    }

    unsafe fn field<T: ConcreteCFType>(dict: &Description, key: CFStringRef) -> Option<T> {
        unsafe { value(dict, key) }?.downcast()
    }

    unsafe fn value(dict: &Description, key: CFStringRef) -> Option<ItemRef<'_, CFType>> {
        let key = unsafe { CFString::wrap_under_get_rule(key) };
        dict.find(&key)
    }

    /// Query window metadata in Window Server order.
    pub fn list_windows() -> Vec<Win> {
        let Some(entries) = copy_window_info(
            kCGWindowListOptionAll | kCGWindowListExcludeDesktopElements,
            kCGNullWindowID,
        ) else {
            return Vec::new();
        };
        // Core Graphics returns an array of window-description dictionaries.
        let entries: CFArray<Description> =
            unsafe { CFArray::wrap_under_get_rule(entries.as_concrete_TypeRef()) };
        entries.iter().filter_map(|dict| read(&dict)).collect()
    }

    /// Query the description of one window by ID.
    pub fn window(id: u32) -> Option<Win> {
        // The array holds the ids themselves in pointer-sized slots, so build it from pointer-sized values:
        // CFArray::from_copyable(&[u32]) would read past the end of a four-byte slice.
        let ids = CFArray::from_copyable(&[id as usize]);
        let ids: CFArray<u32> = unsafe { CFArray::wrap_under_get_rule(ids.as_concrete_TypeRef()) };
        let entries = create_description_from_array(ids)?;
        entries.get(0).and_then(|dict| read(&dict))
    }
}

#[cfg(not(target_os = "macos"))]
pub fn list_windows() -> Vec<Win> {
    Vec::new()
}

#[cfg(not(target_os = "macos"))]
pub fn window(_id: u32) -> Option<Win> {
    None
}

/// CA_FOLLOW_OWNER replaces the default owner list when set.
pub fn owners() -> Vec<String> {
    match std::env::var_os("CA_FOLLOW_OWNER") {
        Some(owner) => vec![owner.to_string_lossy().into_owned()],
        None => OWNERS.iter().map(|owner| (*owner).to_owned()).collect(),
    }
}

pub const PANEL_MIN: f64 = 320.0;
pub const PANEL_MAX: f64 = 560.0;
pub const TAB_W: f64 = 36.0;
pub const TAB_H: f64 = 84.0;
pub const TAB_BOTTOM: f64 = 96.0;

/// The part of Resolve's window that can be seen, when it's been dragged partly off the right or the bottom:
/// that's where the panel and the tab hang on. A window across two displays is left alone.
pub fn on_displays(target: Rect, displays: &[Rect]) -> Rect {
    let shared = |d: &Rect| {
        let w = target.right().min(d.right()) - target.x.max(d.x);
        let h = target.bottom().min(d.bottom()) - target.y.max(d.y);
        (w.max(0.0), h.max(0.0))
    };
    let hit = || {
        displays
            .iter()
            .filter(|d| shared(d).0 > 0.0 && shared(d).1 > 0.0)
    };
    let Some(right) = hit().map(|d| d.right()).reduce(f64::max) else {
        return target;
    };
    let right = right.min(target.right());
    // The display that edge is on: the panel is as tall as what shows there.
    let bottom = hit()
        .filter(|d| d.x < right && right <= d.right())
        .max_by(|a, b| shared(a).1.total_cmp(&shared(b).1))
        .map_or(target.bottom(), |d| d.bottom().min(target.bottom()));
    Rect {
        w: right - target.x,
        h: bottom - target.y,
        ..target
    }
}

pub fn attached_frame(target: Rect, width: f64) -> Rect {
    let w = width
        .clamp(PANEL_MIN, PANEL_MAX)
        .min((target.w / 2.0).max(PANEL_MIN));
    Rect {
        x: target.right() - w,
        w,
        ..target
    }
}

pub fn tab_frame(target: Rect) -> Rect {
    Rect {
        x: target.right() - TAB_W,
        y: target.bottom() - TAB_BOTTOM - TAB_H,
        w: TAB_W,
        h: TAB_H,
    }
}

pub fn loose_frame(attached: Rect, size: (f64, f64), screen: Rect) -> Rect {
    let margin_x = 12.0_f64.min(screen.w / 2.0);
    let margin_y = 12.0_f64.min(screen.h / 2.0);
    let w = size.0.min(screen.w - 2.0 * margin_x);
    let h = size.1.min(screen.h - 2.0 * margin_y);
    let x = (attached.right() - 16.0 - w).clamp(
        screen.x + margin_x,
        (screen.right() - margin_x - w).max(screen.x + margin_x),
    );
    let y = (attached.y + 16.0).clamp(
        screen.y + margin_y,
        (screen.bottom() - margin_y - h).max(screen.y + margin_y),
    );
    Rect { x, y, w, h }
}

pub fn restore_frame(saved: Option<Rect>, screens: &[Rect]) -> Rect {
    let frame = saved.unwrap_or(Rect {
        x: 0.0,
        y: 0.0,
        w: 420.0,
        h: 560.0,
    });
    let w = frame.w.max(PANEL_MIN);
    let h = frame.h.max(420.0);
    if saved.is_some() {
        for screen in screens {
            let candidate = Rect {
                w: w.min(screen.w),
                h: h.min(screen.h),
                ..frame
            };
            let title_width = candidate.right().min(screen.right()) - candidate.x.max(screen.x);
            let title_height =
                (candidate.y + 40.0).min(screen.bottom()) - candidate.y.max(screen.y);
            if title_width >= 120.0 && title_height >= 40.0 {
                return candidate;
            }
        }
    }
    let Some(screen) = screens.first() else {
        return Rect { w, h, ..frame };
    };
    let w = w.min(screen.w);
    let h = h.min(screen.h);
    Rect {
        x: screen.x + (screen.w - w) / 2.0,
        y: screen.y + (screen.h - h) / 2.0,
        w,
        h,
    }
}

#[derive(Default)]
pub struct Pace {
    previous: Option<Rect>,
    changed_at: Option<Instant>,
}

impl Pace {
    pub fn next(&mut self, seen: Option<Rect>, now: Instant) -> Duration {
        let previous = std::mem::replace(&mut self.previous, seen);
        let Some(frame) = seen else {
            self.changed_at = None;
            return Duration::from_millis(1000);
        };
        if previous.is_some_and(|previous| previous != frame) {
            self.changed_at = Some(now);
        }
        if self
            .changed_at
            .is_some_and(|change| now.duration_since(change) < Duration::from_millis(500))
        {
            Duration::from_millis(16)
        } else {
            Duration::from_millis(150)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rect(x: f64, y: f64, w: f64, h: f64) -> Rect {
        Rect { x, y, w, h }
    }

    fn win(window: u32, width: f64) -> Win {
        Win {
            window,
            pid: 9,
            owner: OWNERS[0].into(),
            layer: 0,
            alpha: 1.0,
            frame: rect(-800.0, 30.0, width, 500.0),
            on_screen: true,
        }
    }

    #[test]
    fn choose_filters_non_main_windows_and_preserves_front_order() {
        let wins = [
            Win {
                owner: "Finder".into(),
                ..win(1, 3000.0)
            },
            Win {
                layer: 1,
                ..win(2, 3000.0)
            },
            Win {
                alpha: 0.0,
                ..win(3, 3000.0)
            },
            win(4, 639.0),
            Win {
                frame: rect(0.0, 0.0, 3000.0, 399.0),
                ..win(5, 3000.0)
            },
            win(6, 640.0),
            Win {
                owner: OWNERS[1].into(),
                ..win(7, 800.0)
            },
            win(8, 800.0),
        ];
        assert_eq!(choose(&wins[..5], OWNERS, None), None);
        assert_eq!(
            choose(&wins, OWNERS, Some(2)),
            Some(Target {
                window: 7,
                pid: 9,
                frame: wins[6].frame,
                on_screen: true,
            })
        );
    }

    #[test]
    fn choose_prefers_on_screen_then_keeps_a_large_enough_preference() {
        let wins = [
            Win {
                on_screen: false,
                ..win(1, 2400.0)
            },
            win(2, 1400.0),
            win(3, 700.0),
            win(4, 699.0),
        ];
        let chosen = |prefer| choose(&wins, OWNERS, prefer).map(|target| target.window);
        assert_eq!(chosen(Some(1)), Some(2));
        assert_eq!(chosen(Some(3)), Some(3));
        assert_eq!(chosen(Some(4)), Some(2));
        assert_eq!(
            choose(&wins[..1], OWNERS, None).map(|target| target.on_screen),
            Some(false)
        );
    }

    #[test]
    fn attached_hugs_right_edge_and_clamps_width() {
        let target = rect(-1200.0, 50.0, 1200.0, 800.0);
        assert_eq!(
            attached_frame(target, 380.0),
            rect(-380.0, 50.0, 380.0, 800.0)
        );
        assert_eq!(attached_frame(target, 100.0).w, PANEL_MIN);
        assert_eq!(attached_frame(target, 800.0).w, PANEL_MAX);
        assert_eq!(attached_frame(rect(0.0, 0.0, 700.0, 500.0), 500.0).w, 350.0);
        assert_eq!(
            attached_frame(rect(0.0, 0.0, 600.0, 500.0), 500.0).w,
            PANEL_MIN
        );
    }

    #[test]
    fn a_window_dragged_partly_off_keeps_the_panel_on_the_display() {
        let main = rect(0.0, 0.0, 1728.0, 1117.0);
        let right = rect(1728.0, 200.0, 1000.0, 600.0);
        let inside = rect(100.0, 40.0, 1400.0, 900.0);
        assert_eq!(on_displays(inside, &[main, right]), inside);
        // only a strip of its left side still shows
        let strip = on_displays(rect(1600.0, 40.0, 1400.0, 900.0), &[main]);
        assert_eq!(strip, rect(1600.0, 40.0, 128.0, 900.0));
        assert_eq!(
            attached_frame(strip, 380.0),
            rect(1408.0, 40.0, 320.0, 900.0)
        );
        assert_eq!(tab_frame(strip).x, 1692.0);
        // off the bottom: the message box is at the panel's foot
        assert_eq!(
            on_displays(rect(100.0, 600.0, 1400.0, 900.0), &[main]).h,
            517.0
        );
        // across two displays: the right edge is on the second one, which ends higher
        assert_eq!(
            on_displays(rect(1000.0, 100.0, 1400.0, 900.0), &[main, right]),
            rect(1000.0, 100.0, 1400.0, 700.0)
        );
        // no display known yet
        assert_eq!(on_displays(inside, &[]), inside);
    }

    #[test]
    fn tab_is_inset_from_bottom() {
        let target = rect(-1200.0, 50.0, 1200.0, 800.0);
        assert_eq!(tab_frame(target), rect(-36.0, 670.0, 36.0, 84.0));
    }

    #[test]
    fn loose_frame_keeps_the_corner_inset_and_fits_inside_the_screen() {
        let screen = rect(-1200.0, 50.0, 1200.0, 800.0);
        assert_eq!(
            loose_frame(rect(-400.0, 50.0, 400.0, 800.0), (420.0, 560.0), screen),
            rect(-436.0, 66.0, 420.0, 560.0)
        );
        assert_eq!(
            loose_frame(rect(-100.0, 700.0, 400.0, 800.0), (420.0, 560.0), screen),
            rect(-432.0, 278.0, 420.0, 560.0)
        );
        assert_eq!(
            loose_frame(rect(-1600.0, 0.0, 400.0, 800.0), (1600.0, 900.0), screen),
            rect(-1188.0, 62.0, 1176.0, 776.0)
        );
    }

    #[test]
    fn restore_preserves_reachable_title_bars_and_centers_unreachable_ones() {
        let screens = [
            rect(0.0, 0.0, 1000.0, 800.0),
            rect(-800.0, -100.0, 800.0, 600.0),
        ];
        assert_eq!(
            restore_frame(None, &screens),
            rect(290.0, 120.0, 420.0, 560.0)
        );
        let reachable = rect(-120.0, -50.0, 420.0, 560.0);
        assert_eq!(restore_frame(Some(reachable), &screens), reachable);
        for unreachable in [
            rect(-119.0, -50.0, 420.0, 560.0),
            rect(20.0, 761.0, 420.0, 560.0),
        ] {
            assert_eq!(
                restore_frame(Some(unreachable), &screens),
                rect(290.0, 120.0, 420.0, 560.0)
            );
        }
    }

    #[test]
    fn restore_clamps_dimensions_to_the_selected_screen() {
        let screen = rect(0.0, 0.0, 1000.0, 800.0);
        assert_eq!(
            restore_frame(Some(rect(30.0, 20.0, 200.0, 300.0)), &[screen]),
            rect(30.0, 20.0, 320.0, 420.0)
        );
        assert_eq!(
            restore_frame(Some(rect(30.0, 20.0, 1200.0, 1000.0)), &[screen]),
            rect(30.0, 20.0, 1000.0, 800.0)
        );
        assert_eq!(
            restore_frame(None, &[rect(-200.0, 0.0, 200.0, 300.0)]),
            rect(-200.0, 0.0, 200.0, 300.0)
        );
    }

    #[test]
    fn pace_stays_fast_for_half_a_second_after_each_change() {
        let mut pace = Pace::default();
        let start = Instant::now();
        let a = Some(rect(0.0, 0.0, 800.0, 600.0));
        let b = Some(rect(1.0, 0.0, 800.0, 600.0));
        let c = Some(rect(1.0, 0.0, 900.0, 600.0));
        let at = |ms| start + Duration::from_millis(ms);
        let ms = Duration::from_millis;
        assert_eq!(pace.next(None, at(0)), ms(1000));
        assert_eq!(pace.next(a, at(1000)), ms(150));
        assert_eq!(pace.next(b, at(1150)), ms(16));
        assert_eq!(pace.next(c, at(1450)), ms(16));
        assert_eq!(pace.next(c, at(1949)), ms(16));
        assert_eq!(pace.next(c, at(1950)), ms(150));
        assert_eq!(pace.next(b, at(2100)), ms(16));
        assert_eq!(pace.next(None, at(2116)), ms(1000));
        assert_eq!(pace.next(b, at(2120)), ms(150));
    }
}
