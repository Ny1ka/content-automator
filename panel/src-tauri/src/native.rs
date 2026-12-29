//! The few AppKit calls behind the panel's two looks (ADR 0041). Everything here runs on the main thread.

use std::cell::RefCell;
use std::ptr::NonNull;
use std::sync::mpsc::Sender;

use block2::RcBlock;
use objc2::rc::Retained;
use objc2::runtime::{AnyObject, Bool};
use objc2::{MainThreadMarker, MainThreadOnly};
use objc2_app_kit::{
    NSAppearance, NSAppearanceCustomization, NSAppearanceNameDarkAqua,
    NSApplicationActivationOptions, NSAutoresizingMaskOptions, NSBezierPath, NSColor, NSEvent,
    NSEventMask, NSImage, NSImageResizingMode, NSModalResponse, NSModalResponseOK, NSOpenPanel,
    NSRunningApplication, NSScreen, NSVisualEffectBlendingMode, NSVisualEffectMaterial,
    NSVisualEffectState, NSVisualEffectView, NSWindow, NSWindowCollectionBehavior,
    NSWindowOrderingMode, NSWindowStyleMask, NSWorkspace,
    NSWorkspaceActiveSpaceDidChangeNotification, NSWorkspaceDidActivateApplicationNotification,
    NSWorkspaceDidLaunchApplicationNotification, NSWorkspaceDidTerminateApplicationNotification,
};
use objc2_foundation::{
    NSArray, NSEdgeInsets, NSNotification, NSPoint, NSRect, NSSize, NSString, NSURL,
};

use crate::follow::Rect;

/// `radius-window` and `radius-lg` in design/system-v2/tokens.json.
const WINDOW_RADIUS: f64 = 26.0;
const TAB_RADIUS: f64 = 12.0;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Chrome {
    Free,
    Panel,
    Tab,
}

/// Height of the primary display: AppKit counts up from its bottom, the window list down from its top.
fn primary_height(mtm: MainThreadMarker) -> f64 {
    NSScreen::screens(mtm)
        .firstObject()
        .map_or(0.0, |s| s.frame().size.height)
}

fn to_ns(r: Rect, mtm: MainThreadMarker) -> NSRect {
    NSRect::new(
        NSPoint::new(r.x, primary_height(mtm) - r.y - r.h),
        NSSize::new(r.w, r.h),
    )
}

fn from_ns(r: NSRect, mtm: MainThreadMarker) -> Rect {
    Rect {
        x: r.origin.x,
        y: primary_height(mtm) - r.origin.y - r.size.height,
        w: r.size.width,
        h: r.size.height,
    }
}

/// Every display's usable area (without the menu bar and Dock), the primary one first.
pub fn screens(mtm: MainThreadMarker) -> Vec<Rect> {
    NSScreen::screens(mtm)
        .iter()
        .map(|s| from_ns(s.visibleFrame(), mtm))
        .collect()
}

/// Every display whole.
pub fn displays(mtm: MainThreadMarker) -> Vec<Rect> {
    NSScreen::screens(mtm)
        .iter()
        .map(|s| from_ns(s.frame(), mtm))
        .collect()
}

pub fn frame(win: &NSWindow, mtm: MainThreadMarker) -> Rect {
    from_ns(win.frame(), mtm)
}

pub fn set_frame(win: &NSWindow, r: Rect, mtm: MainThreadMarker) {
    win.setFrame_display(to_ns(r, mtm), true);
}

/// Rounded corners for the system's blur. Without it square corners show behind the round ones. The mask
/// stretches from its middle, so one small picture fits every size.
fn mask(chrome: Chrome) -> Option<Retained<NSImage>> {
    let r = match chrome {
        Chrome::Panel => return None,
        Chrome::Free => WINDOW_RADIUS,
        Chrome::Tab => TAB_RADIUS,
    };
    let side = 2.0 * r + 1.0;
    // The tab's right side is Resolve's edge: draw it past the picture, so only its left corners are round.
    let extra = if chrome == Chrome::Tab { r } else { 0.0 };
    let draw = RcBlock::new(move |rect: NSRect| -> Bool {
        let shape = NSRect::new(
            rect.origin,
            NSSize::new(rect.size.width + extra, rect.size.height),
        );
        NSColor::blackColor().set();
        NSBezierPath::bezierPathWithRoundedRect_xRadius_yRadius(shape, r, r).fill();
        Bool::YES
    });
    let image =
        NSImage::imageWithSize_flipped_drawingHandler(NSSize::new(side, side), false, &draw);
    image.setCapInsets(NSEdgeInsets {
        top: r,
        left: r,
        bottom: r,
        right: r,
    });
    image.setResizingMode(NSImageResizingMode::Stretch);
    Some(image)
}

/// The see-through grey behind the page. `active`: macOS flattens it otherwise whenever Resolve has focus.
pub fn add_glass(win: &NSWindow, mtm: MainThreadMarker) -> Option<Retained<NSVisualEffectView>> {
    let content = win.contentView()?;
    let glass = NSVisualEffectView::initWithFrame(NSVisualEffectView::alloc(mtm), content.bounds());
    glass.setMaterial(NSVisualEffectMaterial::Sidebar);
    glass.setBlendingMode(NSVisualEffectBlendingMode::BehindWindow);
    glass.setState(NSVisualEffectState::Active);
    glass.setAutoresizingMask(
        NSAutoresizingMaskOptions::ViewWidthSizable | NSAutoresizingMaskOptions::ViewHeightSizable,
    );
    content.addSubview_positioned_relativeTo(&glass, NSWindowOrderingMode::Below, None);
    Some(glass)
}

/// Frame style, corners, shadow, theme and desktops for one of the three looks.
pub fn dress(win: &NSWindow, glass: Option<&NSVisualEffectView>, chrome: Chrome) {
    if win.isMiniaturized() {
        win.deminiaturize(None);
    }
    let responder = win.firstResponder();
    let free = chrome == Chrome::Free;
    win.setStyleMask(if free {
        NSWindowStyleMask::Titled
            | NSWindowStyleMask::Closable
            | NSWindowStyleMask::Miniaturizable
            | NSWindowStyleMask::Resizable
            | NSWindowStyleMask::FullSizeContentView
    } else {
        NSWindowStyleMask::Borderless
    });
    win.setContentMinSize(if free {
        NSSize::new(320.0, 420.0)
    } else {
        NSSize::new(1.0, 1.0)
    });
    win.setHasShadow(free);
    win.setMovable(free);
    win.setCollectionBehavior(if free {
        NSWindowCollectionBehavior::Managed | NSWindowCollectionBehavior::FullScreenNone
    } else {
        // Resolve can be on any desktop, or full screen on its own; the panel shows only while Resolve does.
        NSWindowCollectionBehavior::CanJoinAllSpaces
            | NSWindowCollectionBehavior::FullScreenAuxiliary
            | NSWindowCollectionBehavior::IgnoresCycle
    });
    // Over Resolve: always dark. On its own: follow the Mac. The page's prefers-color-scheme follows this too.
    let dark = NSAppearance::appearanceNamed(unsafe { NSAppearanceNameDarkAqua });
    win.setAppearance(if free { None } else { dark.as_deref() });
    if let Some(glass) = glass {
        glass.setMaskImage(mask(chrome).as_deref());
    }
    // Changing the frame style drops the focus, and with it the cursor in a half-typed message.
    if let Some(r) = responder {
        win.makeFirstResponder(Some(&r));
    }
    win.invalidateShadow();
}

/// Who's in front: Resolve or this app (the panel stays above Resolve's window), or something else (the
/// panel goes back to sitting directly on Resolve's window, behind that app).
pub fn front_pid() -> Option<i32> {
    NSWorkspace::sharedWorkspace()
        .frontmostApplication()
        .map(|a| a.processIdentifier())
}

pub fn place_above(win: &NSWindow, resolve_window: u32, front: bool) {
    // NSFloatingWindowLevel while Resolve or the panel is in front: clicking Resolve then never covers the
    // panel, not even for a frame.
    win.setLevel(if front { 3 } else { 0 });
    if front {
        if !win.isVisible() {
            win.orderFrontRegardless();
        }
    } else {
        win.orderWindow_relativeTo(NSWindowOrderingMode::Above, resolve_window as isize);
    }
}

/// Someone asked for the panel: in front of every app, with the keyboard.
pub fn focus(win: &NSWindow) {
    win.orderFrontRegardless(); // the app behind a menu-bar icon isn't the active one
    win.makeKeyWindow();
}

/// `focus`: it was asked for. When Resolve quits it wasn't: the window stays as far back as it was.
pub fn show_free(win: &NSWindow, focus: bool) {
    if win.level() != 0 {
        win.setLevel(0);
    }
    if win.isMiniaturized() {
        win.deminiaturize(None);
    }
    if focus {
        self::focus(win);
    } else if !win.isVisible() {
        win.orderFrontRegardless();
    }
}

pub fn hide(win: &NSWindow) {
    win.orderOut(None);
}

pub fn activate_app(pid: i32) {
    if let Some(app) = NSRunningApplication::runningApplicationWithProcessIdentifier(pid) {
        app.activateWithOptions(NSApplicationActivationOptions::empty());
    }
}

pub fn reduce_motion() -> bool {
    NSWorkspace::sharedWorkspace().accessibilityDisplayShouldReduceMotion()
}

/// Wake the follower the moment something moves: mouse events in other apps (macOS asks no permission for
/// these, only for keys), and apps or desktops changing.
pub fn wake_on_changes(tx: &Sender<()>) {
    let send = tx.clone();
    let on_mouse = RcBlock::new(move |_: NonNull<NSEvent>| {
        let _ = send.send(());
    });
    let mouse =
        NSEventMask::LeftMouseDown | NSEventMask::LeftMouseDragged | NSEventMask::LeftMouseUp;
    let monitor = NSEvent::addGlobalMonitorForEventsMatchingMask_handler(mouse, &on_mouse);
    std::mem::forget(monitor); // for the app's whole life

    let center = NSWorkspace::sharedWorkspace().notificationCenter();
    for name in unsafe {
        [
            NSWorkspaceDidActivateApplicationNotification,
            NSWorkspaceDidLaunchApplicationNotification,
            NSWorkspaceDidTerminateApplicationNotification,
            NSWorkspaceActiveSpaceDidChangeNotification,
        ]
    } {
        let send = tx.clone();
        let on_note = RcBlock::new(move |_: NonNull<NSNotification>| {
            let _ = send.send(());
        });
        let observer = unsafe {
            center.addObserverForName_object_queue_usingBlock(
                Some(name),
                None::<&AnyObject>,
                None,
                &on_note,
            )
        };
        std::mem::forget(observer);
    }
}

thread_local! {
    static CHOOSING: RefCell<Option<Retained<NSOpenPanel>>> = const { RefCell::new(None) };
}

/// Ask for videos and folders, any number of them. The answer goes to `tx`, empty when it's cancelled. Asked
/// again while the dialog is up, that one comes to the front.
pub fn choose_footage(dir: Option<String>, types: &[&str], tx: Sender<Vec<String>>) {
    let Some(mtm) = MainThreadMarker::new() else {
        let _ = tx.send(Vec::new());
        return;
    };
    if let Some(up) = CHOOSING.with(|c| c.borrow().clone()) {
        up.makeKeyAndOrderFront(None);
        let _ = tx.send(Vec::new());
        return;
    }
    let panel = NSOpenPanel::openPanel(mtm);
    panel.setLevel(8); // NSModalPanelWindowLevel: above the panel, which floats over Resolve
    CHOOSING.with(|c| *c.borrow_mut() = Some(panel.clone()));
    panel.setCanChooseFiles(true);
    panel.setCanChooseDirectories(true);
    panel.setAllowsMultipleSelection(true);
    let types: Vec<_> = types.iter().map(|t| NSString::from_str(t)).collect();
    #[allow(deprecated)]
    // its replacement needs a UTType for each, and mkv and flv have none on a clean Mac
    panel.setAllowedFileTypes(Some(&NSArray::from_retained_slice(&types)));
    if let Some(dir) = dir {
        panel.setDirectoryURL(Some(&NSURL::fileURLWithPath(&NSString::from_str(&dir))));
    }
    let picked = panel.clone();
    let done = RcBlock::new(move |answer: NSModalResponse| {
        CHOOSING.with(|c| c.borrow_mut().take());
        let urls = picked.URLs();
        let paths = if answer == NSModalResponseOK {
            urls.iter()
                .filter_map(|u| u.path())
                .map(|p| p.to_string())
                .collect()
        } else {
            Vec::new()
        };
        let _ = tx.send(paths);
    });
    panel.beginWithCompletionHandler(&done);
}
