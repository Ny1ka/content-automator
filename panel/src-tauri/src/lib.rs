//! Content Automator's menu-bar app (M7.2, ADR 0036): a tray icon, the panel's popover under it
//! (`index.html#/menubar`) and, on demand, the full window (`index.html#/window`). The engine does the
//! work; this shell only gives the page the host functions in `host.rs`.

pub mod follow;
pub mod host;
pub mod login;

use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::image::Image;
use tauri::menu::{CheckMenuItem, Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_positioner::{Position, WindowExt};

const POPOVER: &str = "popover";
const MAIN: &str = "main";
const TRAY: &str = "ca";
const POPOVER_SIZE: (f64, f64) = (360.0, 420.0); // the mockup's width; the page then fits the height
/// A click on the icon while the popover is open first blurs it (which hides it), then arrives as a click:
/// without this, that click would show it again.
const REOPEN_GUARD: Duration = Duration::from_millis(250);

#[derive(Default)]
struct Shell {
    hidden_at: Mutex<Option<Instant>>,
    tray_seen: Mutex<bool>,
}

fn tray_png(state: &str) -> Image<'static> {
    let bytes: &'static [u8] = match state {
        "working" => include_bytes!("../icons/tray-working.png"),
        "paused" => include_bytes!("../icons/tray-paused.png"),
        _ => include_bytes!("../icons/tray-idle.png"),
    };
    Image::from_bytes(bytes).expect("tray icons are valid PNGs")
}

fn popover(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window(POPOVER)
}

fn toggle_popover(app: &AppHandle, force_show: bool) -> tauri::Result<()> {
    let Some(win) = popover(app) else {
        return Ok(());
    };
    let shell = app.state::<Shell>();
    let just_hidden = shell
        .hidden_at
        .lock()
        .unwrap()
        .is_some_and(|t| t.elapsed() < REOPEN_GUARD);
    if !force_show && (win.is_visible()? || just_hidden) {
        return win.hide();
    }
    let at = if *shell.tray_seen.lock().unwrap() {
        Position::TrayBottomCenter
    } else {
        Position::TopRight
    };
    let _ = win.move_window(at);
    win.show()?;
    win.set_focus()
}

fn show_main(app: &AppHandle, tab: Option<&str>) -> tauri::Result<()> {
    let route = host::window_route(tab);
    if let Some(win) = app.get_webview_window(MAIN) {
        win.eval(format!("window.location.hash = {}", json!(route)))?;
        win.show()?;
        win.unminimize()?;
        return win.set_focus();
    }
    let win = WebviewWindowBuilder::new(
        app,
        MAIN,
        WebviewUrl::App(format!("index.html{route}").into()),
    )
    .title("Content Automator")
    .inner_size(420.0, 760.0)
    .min_inner_size(360.0, 480.0)
    .build()?;
    win.set_focus()
}

/// The menu ticks the item itself; write or remove the agent to match, and untick it again if that failed.
fn toggle_login(item: &CheckMenuItem<tauri::Wry>) {
    let on = item.is_checked().unwrap_or(false);
    let done = match (login::home(), std::env::current_exe()) {
        (Some(home), Ok(exe)) => login::set(&home, &exe, on).is_ok(),
        _ => false,
    };
    if !done {
        let _ = item.set_checked(!on);
    }
}

// ------------------------------------------------------------------ commands (panel/src/api/tauriHost.ts)

#[tauri::command]
fn daemon_info() -> Value {
    match host::data_dir() {
        Some(dir) => host::daemon_info_from(&dir),
        None => json!({ "ok": false, "error": "no home folder" }),
    }
}

#[tauri::command]
fn resolve_status() -> Value {
    // Resolve's scripting connection lives in the engine; the page asks it over RPC (resolve.status).
    json!({ "ok": false, "error": "the menu-bar app doesn't connect to Resolve itself" })
}

#[tauri::command]
async fn choose_file(app: AppHandle, default_path: Option<String>) -> Option<String> {
    let mut d = app.dialog().file().add_filter("Videos", host::VIDEO);
    if let Some(p) = default_path.filter(|p| !p.is_empty()) {
        d = d.set_directory(host::expand(&p));
    }
    d.blocking_pick_file()
        .and_then(|f| f.into_path().ok())
        .map(|p| p.to_string_lossy().into_owned())
}

#[tauri::command]
async fn choose_folder(app: AppHandle, default_path: Option<String>) -> Option<String> {
    let mut d = app.dialog().file();
    if let Some(p) = default_path.filter(|p| !p.is_empty()) {
        d = d.set_directory(host::expand(&p));
    }
    d.blocking_pick_folder()
        .and_then(|f| f.into_path().ok())
        .map(|p| p.to_string_lossy().into_owned())
}

#[tauri::command]
fn open_path(app: AppHandle, path: String) -> Result<(), String> {
    let p = host::openable(&path)?;
    app.opener()
        .open_path(p.to_string_lossy(), None::<&str>)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn open_window(app: AppHandle, tab: Option<String>) -> Result<(), String> {
    if let Some(p) = popover(&app) {
        let _ = p.hide();
    }
    show_main(&app, tab.as_deref()).map_err(|e| e.to_string())
}

#[tauri::command]
fn set_status(app: AppHandle, state: String) -> Result<(), String> {
    if !host::valid_state(&state) {
        return Err(format!("unknown state {state}"));
    }
    let tray = app.tray_by_id(TRAY).ok_or("no tray icon")?;
    tray.set_icon_templated(Some(tray_png(&state)))
        .map_err(|e| e.to_string())?;
    let tip = match state.as_str() {
        "working" => "Content Automator: working",
        "paused" => "Content Automator: paused",
        _ => "Content Automator",
    };
    tray.set_tooltip(Some(tip)).map_err(|e| e.to_string())
}

#[tauri::command]
fn fit_popover(app: AppHandle, height: f64) -> Result<(), String> {
    let win = popover(&app).ok_or("no popover")?;
    let h = host::popover_height(height);
    win.set_size(tauri::LogicalSize::new(POPOVER_SIZE.0, h))
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0);
}

// ------------------------------------------------------------------ app

pub fn run() {
    tauri::Builder::default()
        // A second launch shows the running app's popover instead of adding another icon.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            let _ = toggle_popover(app, true);
        }))
        .plugin(tauri_plugin_positioner::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Shell::default())
        .invoke_handler(tauri::generate_handler![
            daemon_info,
            resolve_status,
            choose_file,
            choose_folder,
            open_path,
            open_window,
            set_status,
            fit_popover,
            quit
        ])
        .setup(|app| {
            #[cfg(target_os = "macos")]
            app.set_activation_policy(tauri::ActivationPolicy::Accessory); // menu bar only, no Dock icon

            let win = WebviewWindowBuilder::new(
                app,
                POPOVER,
                WebviewUrl::App("index.html#/menubar".into()),
            )
            .title("Content Automator")
            .inner_size(POPOVER_SIZE.0, POPOVER_SIZE.1)
            .resizable(false)
            .decorations(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(false)
            .build()?;
            let handle = app.handle().clone();
            win.on_window_event(move |e| {
                if let WindowEvent::Focused(false) = e {
                    if let Some(w) = popover(&handle) {
                        let _ = w.hide();
                    }
                    *handle.state::<Shell>().hidden_at.lock().unwrap() = Some(Instant::now());
                }
            });

            let open = MenuItem::with_id(app, "open", "Open the full window", true, None::<&str>)?;
            let quit =
                MenuItem::with_id(app, "quit", "Quit Content Automator", true, None::<&str>)?;
            // Open at login (macOS): on when the installer set it up, off for a dev build until ticked.
            let at_login = CheckMenuItem::with_id(
                app,
                "login",
                "Open at login",
                cfg!(target_os = "macos"),
                login::home().is_some_and(|h| login::enabled(&h)),
                None::<&str>,
            )?;
            let menu = Menu::with_items(app, &[&open, &at_login, &quit])?;
            let login_item = at_login.clone();
            TrayIconBuilder::with_id(TRAY)
                .icon_templated(tray_png("idle"))
                .tooltip("Content Automator")
                .menu(&menu)
                .show_menu_on_left_click(false) // left click: the popover; right click: this menu
                .on_menu_event(move |app, e| match e.id.as_ref() {
                    "open" => {
                        let _ = show_main(app, None);
                    }
                    "quit" => app.exit(0),
                    "login" => toggle_login(&login_item),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    let app = tray.app_handle();
                    tauri_plugin_positioner::on_tray_event(app, &event);
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        *app.state::<Shell>().tray_seen.lock().unwrap() = true;
                        let _ = toggle_popover(app, false);
                    }
                })
                .build(app)?;

            // CA_MENUBAR_SHOW=1 opens the popover at launch (used by the screenshot check).
            if std::env::var_os("CA_MENUBAR_SHOW").is_some() {
                let _ = toggle_popover(app.handle(), true);
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Content Automator");
}
