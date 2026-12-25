// No console window on Windows release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    // `--login-item on|off` (the installer): set "Open at login" and exit, before any window.
    let args: Vec<String> = std::env::args().collect();
    if let Some(code) = ca_menubar::login::from_args(&args) {
        std::process::exit(code);
    }
    ca_menubar::run();
}
