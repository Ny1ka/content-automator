//! Where the panel and Resolve's window are, and which is on top.
//! `CA_FOLLOW_OWNER=<app> cargo run --example follow_state -- <panel app's pid> <label | id>`
use ca_menubar::follow::{choose, list_windows, owners, Rect};

fn show(r: Rect) -> String {
    format!("{:.0},{:.0} {:.0}x{:.0}", r.x, r.y, r.w, r.h)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let pid: i32 = args[1].parse().expect("pid");
    let names = owners();
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let wins = list_windows();
    let panel = wins
        .iter()
        .filter(|w| w.pid == pid && w.layer < 20 && w.frame.h > 60.0)
        .max_by(|a, b| {
            a.on_screen
                .cmp(&b.on_screen)
                .then(a.frame.h.total_cmp(&b.frame.h))
        });
    if args[2] == "id" {
        println!("{}", panel.map_or(0, |w| w.window));
        return;
    }
    let resolve = choose(&wins, &names, None);
    println!(
        "{:<22} panel {}  resolve {}",
        args[2],
        panel.map_or("none".into(), |w| format!(
            "{} shown={} layer={}",
            show(w.frame),
            w.on_screen,
            w.layer
        )),
        resolve.map_or("none".into(), |t| format!(
            "{} shown={}",
            show(t.frame),
            t.on_screen
        )),
    );
}
