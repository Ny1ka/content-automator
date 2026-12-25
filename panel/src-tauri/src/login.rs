//! "Open at login" for the menu-bar app (macOS): a user LaunchAgent that opens the app at login, the same
//! mechanism as the engine's own agent (engine/agent.py). The tray menu's checkbox turns it on and off; the
//! installer turns it on (`--login-item on`, from its postinstall). No new dependency: the plist is small.

use std::path::{Path, PathBuf};

pub const LABEL: &str = "com.contentautomator.menubar";

/// `~/Library/LaunchAgents/com.contentautomator.menubar.plist`.
pub fn plist_path(home: &Path) -> PathBuf {
    home.join("Library/LaunchAgents")
        .join(format!("{LABEL}.plist"))
}

/// What launchd runs: `open -a <the .app>` when this binary is inside a bundle (so LaunchServices starts it
/// like a click would), else the binary itself (a dev build).
pub fn program(exe: &Path) -> Vec<String> {
    let bundle = exe
        .ancestors()
        .find(|p| p.extension().is_some_and(|e| e == "app"));
    match bundle {
        Some(app) => vec![
            "/usr/bin/open".into(),
            "-a".into(),
            app.to_string_lossy().into_owned(),
        ],
        None => vec![exe.to_string_lossy().into_owned()],
    }
}

fn xml_escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

/// The LaunchAgent: run once at login, never kept alive (quitting the app means it stays quit).
pub fn plist(args: &[String]) -> String {
    let items: String = args
        .iter()
        .map(|a| format!("\t\t<string>{}</string>\n", xml_escape(a)))
        .collect();
    format!(
        r#"<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>{LABEL}</string>
	<key>ProgramArguments</key>
	<array>
{items}	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>KeepAlive</key>
	<false/>
	<key>ProcessType</key>
	<string>Interactive</string>
</dict>
</plist>
"#
    )
}

pub fn enabled(home: &Path) -> bool {
    plist_path(home).is_file()
}

/// Turn it on or off. Off only removes the file: the running app keeps running.
pub fn set(home: &Path, exe: &Path, on: bool) -> std::io::Result<()> {
    let p = plist_path(home);
    if on {
        if let Some(dir) = p.parent() {
            std::fs::create_dir_all(dir)?;
        }
        std::fs::write(&p, plist(&program(exe)))
    } else {
        match std::fs::remove_file(&p) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(e),
            _ => Ok(()),
        }
    }
}

pub fn home() -> Option<PathBuf> {
    std::env::var_os("HOME")
        .filter(|h| !h.is_empty())
        .map(PathBuf::from)
}

/// `--login-item on|off` (the installer's postinstall): set it and exit before any window exists.
/// Returns the exit code when the arguments asked for it.
pub fn from_args(args: &[String]) -> Option<i32> {
    let i = args.iter().position(|a| a == "--login-item")?;
    let on = match args.get(i + 1).map(String::as_str) {
        Some("on") => true,
        Some("off") => false,
        _ => {
            eprintln!("usage: --login-item on|off");
            return Some(2);
        }
    };
    let (Some(home), Ok(exe)) = (home(), std::env::current_exe()) else {
        eprintln!("no home folder");
        return Some(1);
    };
    match set(&home, &exe, on) {
        Ok(()) => Some(0),
        Err(e) => {
            eprintln!("couldn't change the login item: {e}");
            Some(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_bundled_app_is_opened_through_launch_services() {
        let exe = Path::new(
            "/Applications/Content Automator.app/Contents/MacOS/content-automator-menubar",
        );
        assert_eq!(
            program(exe),
            ["/usr/bin/open", "-a", "/Applications/Content Automator.app"]
        );
        let dev = Path::new("/repo/panel/src-tauri/target/debug/content-automator-menubar");
        assert_eq!(program(dev), [dev.to_string_lossy()]);
    }

    #[test]
    fn the_plist_escapes_paths_and_never_keeps_the_app_alive() {
        let xml = plist(&["/Apps/A & B <x>.app".into()]);
        assert!(xml.contains("<string>/Apps/A &amp; B &lt;x&gt;.app</string>"));
        assert!(xml.contains("<key>KeepAlive</key>\n\t<false/>"));
        assert!(xml.contains(&format!("<string>{LABEL}</string>")));
    }

    #[test]
    fn turning_it_on_and_off_writes_and_removes_the_agent() {
        let home = std::env::temp_dir().join(format!("ca-login-{}", std::process::id()));
        let exe = Path::new("/Applications/Content Automator.app/Contents/MacOS/x");
        assert!(!enabled(&home));
        set(&home, exe, true).unwrap();
        assert!(enabled(&home));
        set(&home, exe, false).unwrap();
        assert!(!enabled(&home));
        set(&home, exe, false).unwrap(); // already off: fine
        std::fs::remove_dir_all(&home).unwrap();
    }

    #[test]
    fn the_flag_needs_on_or_off() {
        assert_eq!(from_args(&["x".into()]), None);
        assert_eq!(
            from_args(&["x".into(), "--login-item".into(), "maybe".into()]),
            Some(2)
        );
    }
}
