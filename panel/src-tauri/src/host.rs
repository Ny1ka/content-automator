//! What the page may ask of the shell (panel/src/api/host.ts), and nothing more: where the engine is,
//! pick a file or folder, open a media file, open the full window, set the tray state, quit.
//! The checks live in plain functions so they're unit-tested without a window.

use std::path::{Path, PathBuf};

use serde_json::{json, Value};

/// Files the "Play" and "Open" buttons may hand to their default app. Media only: never an app, a script
/// or anything else that would run.
pub const OPENABLE: &[&str] = &[
    "mp4", "mov", "m4v", "mkv", "webm", "avi", "mp3", "wav", "m4a", "aac", "flac", "png", "jpg",
    "jpeg", "gif", "webp", "heic",
];
/// What "Index a VOD" offers (the same list as the Resolve plugin's picker).
pub const VIDEO: &[&str] = &["mp4", "mov", "mkv", "flv", "ts", "m4v"];
/// Tabs of the full window (panel/src/app/App.tsx).
pub const TABS: &[&str] = &["edit", "jobs", "clips", "presets", "polish"];
/// Tray states, each with its own icon.
pub const STATES: &[&str] = &["idle", "working", "paused"];

/// The engine's data folder: `CA_DATA_DIR`, else the per-OS default (ADR 0038 for Windows).
pub fn data_dir() -> Option<PathBuf> {
    if let Some(d) = std::env::var_os("CA_DATA_DIR").filter(|d| !d.is_empty()) {
        return Some(PathBuf::from(d));
    }
    #[cfg(target_os = "macos")]
    let base =
        std::env::var_os("HOME").map(|h| PathBuf::from(h).join("Library/Application Support"));
    #[cfg(windows)]
    let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from);
    #[cfg(all(unix, not(target_os = "macos")))]
    let base = std::env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/share")));
    base.map(|b| b.join("content-automator"))
}

#[cfg(unix)]
fn alive(pid: i64) -> bool {
    let Ok(pid) = libc::pid_t::try_from(pid) else {
        return false;
    };
    if pid <= 0 {
        return false;
    }
    // Signal 0 checks the process exists. EPERM means it exists but belongs to someone else.
    let ok = unsafe { libc::kill(pid, 0) } == 0;
    ok || std::io::Error::last_os_error().raw_os_error() == Some(libc::EPERM)
}

#[cfg(not(unix))]
fn alive(_pid: i64) -> bool {
    true // the connection attempt tells; Windows process checks come with the port (ADR 0038)
}

/// `daemon.json` -> what `CaHost.daemonInfo()` returns, the same shape as the Resolve plugin's.
pub fn daemon_info_from(dir: &Path) -> Value {
    let read = || -> Result<Value, String> {
        let text = std::fs::read_to_string(dir.join("daemon.json")).map_err(|e| e.to_string())?;
        let info: Value = serde_json::from_str(&text).map_err(|e| e.to_string())?;
        let port = info["port"]
            .as_u64()
            .filter(|p| *p > 0 && *p <= 65535)
            .ok_or("no port in daemon.json")?;
        let token = info["token"]
            .as_str()
            .filter(|t| !t.is_empty())
            .ok_or("no token in daemon.json")?;
        let pid = info["pid"].as_i64().ok_or("no pid in daemon.json")?;
        if !alive(pid) {
            return Err("the engine isn't running".into());
        }
        Ok(
            json!({ "ok": true, "url": format!("ws://127.0.0.1:{port}"), "token": token, "version": info["version"] }),
        )
    };
    read().unwrap_or_else(|error| json!({ "ok": false, "error": error }))
}

/// A path the page may open: an existing file with a media extension, resolved (no links to elsewhere).
pub fn openable(path: &str) -> Result<PathBuf, String> {
    let p =
        std::fs::canonicalize(expand(path)).map_err(|_| "that file doesn't exist".to_string())?;
    if !p.is_file() {
        return Err("that isn't a file".into());
    }
    let ext = p
        .extension()
        .and_then(|e| e.to_str())
        .map(str::to_ascii_lowercase)
        .unwrap_or_default();
    if !OPENABLE.contains(&ext.as_str()) {
        return Err(format!(
            "only video, audio and pictures open from here (not .{ext})"
        ));
    }
    Ok(p)
}

/// `~/x` -> the home folder's `x`.
pub fn expand(path: &str) -> PathBuf {
    match (path.strip_prefix("~/"), std::env::var_os("HOME")) {
        (Some(rest), Some(home)) => PathBuf::from(home).join(rest),
        _ => PathBuf::from(path),
    }
}

/// The full window's route for a tab; an unknown tab opens the default one.
pub fn window_route(tab: Option<&str>) -> String {
    match tab.filter(|t| TABS.contains(t)) {
        Some(t) => format!("#/window/{t}"),
        None => "#/window".into(),
    }
}

/// The popover's height for content `height` points tall: never a sliver, never taller than a laptop
/// screen comfortably holds (the page scrolls past that).
pub fn popover_height(height: f64) -> f64 {
    if height.is_finite() {
        height.clamp(240.0, 640.0)
    } else {
        420.0
    }
}

pub fn valid_state(state: &str) -> bool {
    STATES.contains(&state)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("ca-menubar-test-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn daemon_info_reads_the_file_and_checks_the_process() {
        let d = tmp("daemon");
        let me = std::process::id();
        fs::write(
            d.join("daemon.json"),
            format!(r#"{{"port": 51234, "token": "t0k", "pid": {me}, "version": "0.5"}}"#),
        )
        .unwrap();
        let v = daemon_info_from(&d);
        assert_eq!(v["ok"], true);
        assert_eq!(v["url"], "ws://127.0.0.1:51234");
        assert_eq!(v["token"], "t0k");
        assert_eq!(v["version"], "0.5");
    }

    #[test]
    fn daemon_info_says_why_when_it_cant() {
        let d = tmp("missing");
        assert_eq!(daemon_info_from(&d)["ok"], false);
        fs::write(
            d.join("daemon.json"),
            r#"{"port": 0, "token": "x", "pid": 1}"#,
        )
        .unwrap();
        assert_eq!(daemon_info_from(&d)["error"], "no port in daemon.json");
        #[cfg(unix)]
        {
            // pid 2^22+ is past macOS's and Linux's default pid_max: no such process.
            fs::write(
                d.join("daemon.json"),
                r#"{"port": 5, "token": "x", "pid": 4999999}"#,
            )
            .unwrap();
            assert_eq!(daemon_info_from(&d)["error"], "the engine isn't running");
        }
    }

    #[test]
    fn only_existing_media_files_open() {
        let d = tmp("open");
        let clip = d.join("Clip ONE.MP4");
        fs::write(&clip, b"x").unwrap();
        assert_eq!(
            openable(clip.to_str().unwrap()).unwrap(),
            fs::canonicalize(&clip).unwrap()
        );
        let script = d.join("run.command");
        fs::write(&script, b"echo hi").unwrap();
        assert!(openable(script.to_str().unwrap())
            .unwrap_err()
            .contains(".command"));
        assert!(openable(d.to_str().unwrap()).is_err()); // a folder
        assert!(openable(d.join("nope.mp4").to_str().unwrap()).is_err());
        let app = d.join("Thing.app");
        fs::create_dir_all(&app).unwrap();
        assert!(openable(app.to_str().unwrap()).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn a_media_named_link_to_a_script_does_not_open() {
        let d = tmp("link");
        let script = d.join("evil.sh");
        fs::write(&script, b"echo hi").unwrap();
        let link = d.join("innocent.mp4");
        std::os::unix::fs::symlink(&script, &link).unwrap();
        assert!(openable(link.to_str().unwrap()).is_err());
    }

    #[test]
    fn window_routes_and_states_are_allowlisted() {
        assert_eq!(window_route(Some("clips")), "#/window/clips");
        assert_eq!(window_route(Some("../../etc")), "#/window");
        assert_eq!(window_route(None), "#/window");
        assert!(valid_state("working") && !valid_state("rm -rf"));
        assert_eq!(popover_height(380.0), 380.0);
        assert_eq!(popover_height(5.0), 240.0);
        assert_eq!(popover_height(5000.0), 640.0);
        assert_eq!(popover_height(f64::NAN), 420.0);
    }
}
