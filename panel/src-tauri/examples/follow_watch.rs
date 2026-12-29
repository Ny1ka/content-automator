//! Watch how closely the panel follows: prints the panel's and Resolve's right edges and the window order.
//! `CA_FOLLOW_OWNER=<app> cargo run --example follow_watch -- <panel app's pid> <seconds>`
use ca_menubar::follow::{choose, list_windows, owners, window};
use std::time::{Duration, Instant};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let pid: i32 = args[1].parse().expect("pid");
    let secs: f64 = args[2].parse().expect("seconds");
    let names = owners();
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let find = || {
        let wins = list_windows();
        let t = choose(&wins, &names, None).map(|t| t.window);
        let p = wins
            .iter()
            .filter(|w| w.pid == pid && w.frame.w >= 1.0 && w.frame.h > 60.0 && w.layer < 20)
            .max_by(|a, b| a.frame.h.total_cmp(&b.frame.h))
            .map(|w| w.window);
        t.zip(p)
    };
    let Some((r, p)) = find() else {
        println!("no pair of windows");
        return;
    };
    let end = Instant::now() + Duration::from_secs_f64(secs);
    let (mut worst, mut late, mut moved, mut last) = (0.0_f64, 0_u32, 0_u32, 0.0);
    while Instant::now() < end {
        if let (Some(a), Some(b)) = (window(r), window(p)) {
            let edge = a.frame.x + a.frame.w;
            if edge != last {
                moved += 1;
                let gap = (edge - (b.frame.x + b.frame.w)).abs();
                worst = worst.max(gap);
                late += u32::from(gap > 8.0);
            }
            last = edge;
        }
        std::thread::sleep(Duration::from_millis(4));
    }
    println!("moves seen {moved}, worst gap {worst:.0} pt, over 8 pt: {late}");
}
