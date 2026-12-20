//! Thin offline CLI. No network listener, external browser launch or service account.
#![forbid(unsafe_code)]
use sprite_studio::{inspect_with_used_option, Grid, Options, Report};
use std::{env, fs::OpenOptions, io::Write, path::Path, process::ExitCode};
const HELP:&str="sprite-studio 0.1.0 | Offline sprite inspection and comparison

  sprite-studio studio [OUTPUT.html]
  sprite-studio inspect PATH [--cols C --rows R] [--row N] [--used U] [--fps F] [--target T] [--json]
  sprite-studio compare OLD NEW [--old-grid CxR] [--new-grid CxR] [--old-row N] [--new-row N] [--old-used U] [--new-used U] [--fps F] [--target T] [--json]

PATH is a static PNG sheet or a folder of equally sized frame PNGs.
Row numbers start at 1. A grid counts row-major slots, not detected motion.
To exclude trailing padding, use --used with inspect, or --old-used / --new-used with compare.
Folders read only direct .png files, in case-sensitive numeric filename order.
FPS (1..120, default 12) changes playback duration, not frame count.
Target is your plan (1..4096), not a model limit. For named sprite-gen clips,
open the offline Studio and select both your PNG and its manifest.
studio writes a self-contained HTML file (default sprite-studio.html); never overwrites.";
fn number(s: &str, field: &str) -> Result<u32, String> {
    s.parse::<u32>()
        .map_err(|_| format!("{field}: expected a nonnegative whole number"))
}
fn grid(s: &str) -> Result<Grid, String> {
    let (a, b) = s
        .split_once('x')
        .ok_or("grid must look like 8x2 (columns x rows)")?;
    let g = Grid {
        cols: number(a, "grid columns")?,
        rows: number(b, "grid rows")?,
    };
    g.capacity()?;
    Ok(g)
}
fn summary(name: &str, r: &Report) {
    let p = &r.plan;
    println!(
        "{name}: {} | {}x{} px/frame | {} frames / {} slots",
        r.source_kind, r.cell.0, r.cell.1, p.used, p.capacity
    );
    println!(
        "  playback {} fps · {:.3} s | target {} frames · {:.3} s | {} remaining",
        p.fps,
        p.seconds(),
        p.target,
        p.target_seconds(),
        p.remaining()
    );
    for w in &r.warnings {
        println!("  Note: {w}");
    }
}
fn run(args: Vec<String>) -> Result<(), String> {
    let Some((cmd, rest)) = args.split_first() else {
        println!("{HELP}");
        return Ok(());
    };
    match cmd.as_str() {
        "--help" | "-h" | "help" => {
            println!("{HELP}");
            return Ok(());
        }
        "--version" | "-V" => {
            println!("sprite-studio {}", env!("CARGO_PKG_VERSION"));
            return Ok(());
        }
        "studio" => {
            if rest.len() > 1 {
                return Err("studio accepts at most one output HTML path".into());
            }
            let path = Path::new(
                rest.first()
                    .map(String::as_str)
                    .unwrap_or("sprite-studio.html"),
            );
            if !path
                .extension()
                .is_some_and(|x| x.eq_ignore_ascii_case("html"))
            {
                return Err("output must have a .html extension".into());
            }
            let mut f = OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(path)
                .map_err(|e| format!("cannot create new HTML file: {e}"))?;
            f.write_all(include_bytes!("../web/index.html"))
                .map_err(|e| e.to_string())?;
            println!(
                "Open {} in your browser. No server or network is required.",
                path.display()
            );
            return Ok(());
        }
        "inspect" | "compare" => {}
        _ => return Err(format!("unknown command {cmd:?}; try --help")),
    }
    let compare = cmd == "compare";
    let paths = if compare { 2 } else { 1 };
    if rest.len() < paths {
        return Err(format!("{cmd} needs {paths} input path(s)"));
    }
    let (mut a, mut b) = (Options::default(), Options::default());
    let (mut cols, mut rows) = (None, None);
    let mut json = false;
    let mut i = paths;
    let mut seen = std::collections::HashSet::new();
    while i < rest.len() {
        let flag = rest[i].as_str();
        i += 1;
        if !seen.insert(flag) {
            return Err(format!("duplicate option {flag}"));
        }
        if flag == "--json" {
            json = true;
            continue;
        }
        let v = rest
            .get(i)
            .ok_or_else(|| format!("missing value for {flag}"))?;
        i += 1;
        match flag {
            "--cols" if !compare => cols = Some(number(v, flag)?),
            "--rows" if !compare => rows = Some(number(v, flag)?),
            "--row" if !compare => a.row = Some(number(v, flag)?),
            "--old-row" if compare => a.row = Some(number(v, flag)?),
            "--new-row" if compare => b.row = Some(number(v, flag)?),
            "--used" if !compare => a.used = Some(number(v, flag)?),
            "--old-grid" if compare => a.grid = Some(grid(v)?),
            "--new-grid" if compare => b.grid = Some(grid(v)?),
            "--old-used" if compare => a.used = Some(number(v, flag)?),
            "--new-used" if compare => b.used = Some(number(v, flag)?),
            "--fps" => {
                let n = Some(number(v, flag)?);
                a.fps = n;
                b.fps = n;
            }
            "--target" => {
                let n = Some(number(v, flag)?);
                a.target = n;
                b.target = n;
            }
            _ => return Err(format!("unsupported {cmd} option: {flag}")),
        }
    }
    if cols.is_some() || rows.is_some() {
        a.grid = Some(Grid {
            cols: cols.unwrap_or(1),
            rows: rows.unwrap_or(1),
        });
    }
    let old = inspect_with_used_option(
        Path::new(&rest[0]),
        a,
        if compare { "--old-used" } else { "--used" },
    )
    .map_err(|e| format!("first input: {e}"))?;
    if compare {
        let new = inspect_with_used_option(Path::new(&rest[1]), b, "--new-used")
            .map_err(|e| format!("second input: {e}"))?;
        let delta = new.plan.used as i32 - old.plan.used as i32;
        if json {
            println!("{{\"schema_version\":1,\"previous\":{},\"current\":{},\"frame_delta\":{},\"same_cell_size\":{}}}",old.json(),new.json(),delta,old.cell==new.cell);
        } else {
            summary("Previous", &old);
            summary("Current", &new);
            println!("Change: {delta:+} frame(s)");
            if old.cell != new.cell {
                println!("Note: cell dimensions differ; compare alignment visually.");
            }
        }
    } else if json {
        println!("{{\"schema_version\":1,\"asset\":{}}}", old.json());
    } else {
        summary("Asset", &old);
    }
    Ok(())
}
fn main() -> ExitCode {
    let args = env::args_os()
        .skip(1)
        .map(|x| {
            x.into_string()
                .map_err(|_| "CLI paths and arguments must be UTF-8".to_owned())
        })
        .collect::<Result<Vec<_>, _>>();
    match args.and_then(run) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("sprite-studio: {e}");
            ExitCode::from(2)
        }
    }
}
