use std::thread;
use std::time::{Duration, Instant};

use ca_menubar::follow::{choose, list_windows, owners, window, Target};

#[derive(Default)]
struct Timing {
    count: u32,
    total: Duration,
    max: Duration,
}

impl Timing {
    fn measure<T>(&mut self, call: impl FnOnce() -> T) -> T {
        let start = Instant::now();
        let result = call();
        let elapsed = start.elapsed();
        self.count += 1;
        self.total += elapsed;
        self.max = self.max.max(elapsed);
        result
    }

    fn print(&self, name: &str) {
        if self.count == 0 {
            println!("{name}: no samples");
        } else {
            let average = self.total.as_secs_f64() * 1e6 / f64::from(self.count);
            let max = self.max.as_secs_f64() * 1e6;
            println!(
                "{name}: avg {average:.1} µs, max {max:.1} µs ({} calls)",
                self.count
            );
        }
    }
}

fn main() {
    let names = owners();
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    println!("Owners: {names:?}");

    let end = Instant::now() + Duration::from_secs(3);
    let mut full = Timing::default();
    let mut single = Timing::default();
    let mut previous: Option<Target> = None;

    while Instant::now() < end {
        let wins = full.measure(list_windows);
        let target = choose(&wins, &names, previous.map(|target| target.window));
        if let Some(target) = target {
            single.measure(|| window(target.window));
        }
        if full.count == 1 || target != previous {
            println!("Target: {target:?}");
        }
        previous = target;
        thread::sleep(Duration::from_millis(16).min(end.saturating_duration_since(Instant::now())));
    }

    full.print("list_windows()");
    single.print("window(id)");
}
