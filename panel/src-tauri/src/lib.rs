//! Content Automator's Mac app (ADR 0036, ADR 0041): a menu-bar icon and one panel (`index.html#/window`)
//! that sits on DaVinci Resolve's edge while Resolve is open and is a window of its own when it isn't.
//! The engine does the work; this shell only gives the page the host functions in `host.rs`.

#[cfg(target_os = "macos")]
pub mod attach;
pub mod follow;
pub mod host;
pub mod login;
#[cfg(target_os = "macos")]
pub mod native;
#[cfg(target_os = "macos")]
pub mod notify;
pub mod shell;

use serde_json::{json, Value};
use tauri::image::Image;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Emitter, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

pub const PANEL: &str = "panel";
const TRAY: &str = "ca";

/// The right-click menu's "I'm streaming": the page knows the engine's answer and keeps it in step.
struct Streaming(CheckMenuItem<tauri::Wry>);

fn tray_png(state: &str) -> Image<'static> {
    let bytes: &'static [u8] = match state {
        "working" => include_bytes!("../icons/tray-working.png"),
        "paused" => include_bytes!("../icons/tray-paused.png"),
        _ => include_bytes!("../icons/tray-idle.png"),
    };
    Image::from_bytes(bytes).expect("tray icons are valid PNGs")
}

fn panel(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window(PANEL)
}

/// Tells Resolve's plugin (panel/plugin/handoff.js) that this app shows the panel. Written again each time the
/// panel is asked for: the plugin only believes an answer that's newer than its question.
#[cfg(target_os = "macos")]
fn say_ready() {
    let dir = host::data_dir().unwrap_or_default();
    let _ = std::fs::create_dir_all(&dir);
    let me = json!({ "pid": std::process::id(), "version": env!("CARGO_PKG_VERSION") });
    let _ = std::fs::write(dir.join("shell.json"), me.to_string());
}

/// Bring the panel up: over Resolve if that's open, else as its own window.
fn open_panel(app: &AppHandle) {
    #[cfg(target_os = "macos")]
    say_ready();
    #[cfg(target_os = "macos")]
    if let Some(p) = app.try_state::<attach::Panel>() {
        p.open();
    }
    #[cfg(not(target_os = "macos"))]
    if let Some(w) = panel(app) {
        let _ = w
            .show()
            .and_then(|()| w.unminimize())
            .and_then(|()| w.set_focus());
    }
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

/// Videos and folders in one dialog: Tauri's own picks one kind or the other.
#[tauri::command]
async fn choose_footage(app: AppHandle, default_path: Option<String>) -> Vec<String> {
    let dir = default_path
        .filter(|p| !p.is_empty())
        .map(|p| host::expand(&p).to_string_lossy().into_owned());
    #[cfg(target_os = "macos")]
    {
        let (tx, rx) = std::sync::mpsc::channel();
        let shown = app.run_on_main_thread(move || native::choose_footage(dir, host::VIDEO, tx));
        if shown.is_err() {
            return Vec::new();
        }
        tauri::async_runtime::spawn_blocking(move || rx.recv().unwrap_or_default())
            .await
            .unwrap_or_default()
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = (app, dir);
        Vec::new()
    }
}

#[tauri::command]
async fn open_path(app: AppHandle, path: String) -> Result<(), String> {
    // On a thread of its own: a network drive that stopped answering must not freeze the panel.
    tauri::async_runtime::spawn_blocking(move || {
        let p = host::openable(&path)?;
        app.opener()
            .open_path(p.to_string_lossy(), None::<&str>)
            .map_err(|e| e.to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Let the page play one media file, and say where it really is. Nothing else on the disk can be read this way:
/// the scope in tauri.conf.json is empty, and only files `openable` accepts are added to it.
#[tauri::command]
async fn allow_video(app: AppHandle, path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let p = host::openable(&path)?;
        app.asset_protocol_scope()
            .allow_file(&p)
            .map_err(|e| e.to_string())?;
        Ok(p.to_string_lossy().into_owned())
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Whether this app may show notifications. `ask`: put macOS's question to the user if it never was.
#[tauri::command]
async fn can_notify(ask: bool) -> bool {
    #[cfg(target_os = "macos")]
    return tauri::async_runtime::spawn_blocking(move || notify::allowed(ask))
        .await
        .unwrap_or(false);
    #[cfg(not(target_os = "macos"))]
    {
        let _ = ask;
        false
    }
}

#[tauri::command]
fn show_notification(title: String, body: String, chat: Option<String>) {
    #[cfg(target_os = "macos")]
    notify::show(&title, &body, chat.as_deref());
    #[cfg(not(target_os = "macos"))]
    let _ = (title, body, chat);
}

/// The chat of a notification that was clicked, if the page hasn't opened it yet.
#[tauri::command]
fn take_chat() -> Option<String> {
    #[cfg(target_os = "macos")]
    return notify::take_chat();
    #[cfg(not(target_os = "macos"))]
    None
}

#[tauri::command]
fn open_window(app: AppHandle, tab: Option<String>) -> Result<(), String> {
    if let (Some(w), Some(tab)) = (panel(&app), tab) {
        let route = host::window_route(Some(&tab));
        w.eval(format!("window.location.hash = {}", json!(route)))
            .map_err(|e| e.to_string())?;
    }
    open_panel(&app);
    Ok(())
}

/// How the panel sits now: `{mode: "attached" | "free", minimized, width}`. Changes come as `ca-shell` events.
#[tauri::command]
fn shell_state(app: AppHandle) -> Value {
    #[cfg(target_os = "macos")]
    if let Some(p) = app.try_state::<attach::Panel>() {
        return p.state();
    }
    let _ = app;
    json!({ "mode": "free", "minimized": false, "width": shell::PANEL_WIDTH })
}

#[tauri::command]
fn minimize(app: AppHandle, on: bool) {
    #[cfg(target_os = "macos")]
    if let Some(p) = app.try_state::<attach::Panel>() {
        p.minimize(on);
    }
    let _ = (app, on);
}

#[tauri::command]
fn set_width(app: AppHandle, width: f64) {
    #[cfg(target_os = "macos")]
    if let Some(p) = app.try_state::<attach::Panel>() {
        p.set_width(width);
    }
    let _ = (app, width);
}

/// `on`: a key was pressed in the message box, so don't move the window yet. Off: the message was sent.
#[tauri::command]
fn typing(app: AppHandle, on: bool) {
    #[cfg(target_os = "macos")]
    if let Some(p) = app.try_state::<attach::Panel>() {
        p.typing(on);
    }
    let _ = (app, on);
}

#[tauri::command]
fn set_streaming(app: AppHandle, on: bool) -> Result<(), String> {
    let item = app.try_state::<Streaming>().ok_or("no menu")?;
    item.0.set_enabled(true).map_err(|e| e.to_string())?;
    item.0.set_checked(on).map_err(|e| e.to_string())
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
fn quit(app: AppHandle) {
    app.exit(0);
}

// ------------------------------------------------------------------ app

fn build_panel(app: &tauri::App) -> tauri::Result<WebviewWindow> {
    let route = host::window_route(None);
    let b = WebviewWindowBuilder::new(
        app,
        PANEL,
        WebviewUrl::App(format!("index.html{route}").into()),
    )
    .title("Content Automator")
    .inner_size(shell::FREE_SIZE.0, shell::FREE_SIZE.1)
    .min_inner_size(follow::PANEL_MIN, 420.0)
    .visible(false);
    #[cfg(target_os = "macos")]
    let b = b
        .min_inner_size(1.0, 1.0) // it also slides to and from Resolve's edge; native.rs sets the free minimum
        .transparent(true)
        .accept_first_mouse(true) // one click, not two, coming from Resolve
        .title_bar_style(tauri::TitleBarStyle::Overlay)
        .hidden_title(true)
        .traffic_light_position(tauri::LogicalPosition::new(18.0, 26.0));
    b.build()
}

/// Debug builds only: press the panel's own buttons from a script (minimize, open, close, type, send).
#[cfg(all(target_os = "macos", debug_assertions))]
fn listen_on_stdin(app: AppHandle) {
    std::thread::spawn(move || {
        for line in std::io::stdin().lines().map_while(Result::ok) {
            let p = app.state::<attach::Panel>();
            match line.trim() {
                "minimize" => p.minimize(true),
                "open" => p.open(),
                "close" => p.close(),
                "type" => p.typing(true),
                "send" => p.typing(false),
                _ => {}
            }
            println!("{line} -> {}", p.state());
        }
    });
}

pub fn run() {
    tauri::Builder::default()
        // Opening the app again (Finder, a notification, Resolve's plugin) shows the running one's panel.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            open_panel(app)
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            daemon_info,
            resolve_status,
            choose_file,
            choose_folder,
            choose_footage,
            open_path,
            allow_video,
            can_notify,
            show_notification,
            take_chat,
            open_window,
            shell_state,
            minimize,
            set_width,
            typing,
            set_streaming,
            set_status,
            quit
        ])
        .setup(|app| {
            #[cfg(target_os = "macos")]
            app.set_activation_policy(tauri::ActivationPolicy::Accessory); // menu bar only, no Dock icon

            let win = build_panel(app)?;
            #[cfg(target_os = "macos")]
            {
                let dir = host::data_dir().unwrap_or_default();
                app.manage(attach::Panel::start(
                    app.handle(),
                    &win,
                    dir.join("window.json"),
                )?);
                say_ready();
                notify::start(app.handle());
            }
            let handle = app.handle().clone();
            win.on_window_event(move |e| {
                if let WindowEvent::CloseRequested { api, .. } = e {
                    api.prevent_close(); // closing the window never stops the work, or loses the chat
                    #[cfg(target_os = "macos")]
                    handle.state::<attach::Panel>().close();
                    #[cfg(not(target_os = "macos"))]
                    let _ = panel(&handle).map(|w| w.hide());
                }
            });

            let open =
                MenuItem::with_id(app, "open", "Open Content Automator", true, None::<&str>)?;
            // Greyed out until the page has heard from the engine.
            let streaming = CheckMenuItem::with_id(
                app,
                "streaming",
                "I’m streaming",
                false,
                false,
                None::<&str>,
            )?;
            app.manage(Streaming(streaming.clone()));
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
            let line = PredefinedMenuItem::separator(app)?;
            let menu = Menu::with_items(app, &[&open, &streaming, &line, &at_login, &quit])?;
            let login_item = at_login.clone();
            TrayIconBuilder::with_id(TRAY)
                .icon_templated(tray_png("idle"))
                .tooltip("Content Automator")
                .menu(&menu)
                .show_menu_on_left_click(false) // left click: the panel; right click: this menu
                .on_menu_event(move |app, e| match e.id.as_ref() {
                    "open" => open_panel(app),
                    "streaming" => {
                        let on = streaming.is_checked().unwrap_or(false);
                        let _ = app.emit_to(PANEL, "ca-streaming", on);
                    }
                    "quit" => app.exit(0),
                    "login" => toggle_login(&login_item),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        open_panel(tray.app_handle());
                    }
                })
                .build(app)?;

            #[cfg(all(target_os = "macos", debug_assertions))]
            if std::env::var_os("CA_PANEL_STDIN").is_some() {
                listen_on_stdin(app.handle().clone());
            }

            // CA_MENUBAR_SHOW=1 opens the panel at launch (used by the screenshot check).
            if std::env::var_os("CA_MENUBAR_SHOW").is_some() {
                open_panel(app.handle());
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while starting Content Automator")
        .run(|app, event| {
            // `open -b com.contentautomator.menubar` on the running app (Resolve's plugin, a notification).
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen { .. } = event {
                open_panel(app);
            }
            let _ = (app, event);
        });
}
