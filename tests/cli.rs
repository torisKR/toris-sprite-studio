use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Self {
        loop {
            let p = env::temp_dir().join(format!(
                "sprite-studio-test-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&p) {
                Ok(()) => return Self(p),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => panic!("{e}"),
            }
        }
    }
    fn path(&self) -> &str {
        self.0.to_str().unwrap()
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
const A: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/examples/lantern-fox/lantern-fox-a.png"
);
const B: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/examples/lantern-fox/lantern-fox-b.png"
);
fn run(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_sprite-studio"))
        .args(args)
        .output()
        .unwrap()
}
fn ok(args: &[&str]) -> String {
    let o = run(args);
    assert!(o.status.success(), "{:?}", o);
    String::from_utf8(o.stdout).unwrap()
}
fn err(args: &[&str]) -> String {
    let o = run(args);
    assert_eq!(o.status.code(), Some(2));
    String::from_utf8(o.stderr).unwrap()
}
#[test]
fn compare_example_walk() {
    let s = ok(&[
        "compare",
        A,
        B,
        "--old-grid",
        "6x2",
        "--old-row",
        "2",
        "--new-grid",
        "8x2",
        "--new-row",
        "2",
        "--fps",
        "12",
        "--target",
        "12",
        "--json",
    ]);
    assert!(s.contains("\"frame_delta\":2"));
    assert!(s.contains("\"frames\":6"));
    assert!(s.contains("\"frames\":8"));
    assert!(s.contains("\"remaining\":4"));
    assert!(s.contains("\"seconds\":0.666667"));
}
#[test]
fn folder_uses_natural_order_and_ignores_unrelated_files() {
    let d = Scratch::new();
    for name in ["x20.png", "x9.PNG", "x2.png"] {
        fs::copy(A, d.0.join(name)).unwrap();
    }
    fs::write(d.0.join("notes.txt"), "ignore").unwrap();
    let s = ok(&["inspect", d.path(), "--json"]);
    assert!(s.contains("[\"x2.png\",\"x9.PNG\",\"x20.png\"]"));
    assert!(s.contains("\"frames\":3"));
    assert!(err(&["inspect", d.path(), "--cols", "3"]).contains("folder"));
}
#[test]
fn rejects_mixed_folder_dimensions() {
    let d = Scratch::new();
    fs::copy(A, d.0.join("1.png")).unwrap();
    fs::copy(B, d.0.join("2.png")).unwrap();
    assert!(err(&["inspect", d.path()]).contains("dimensions"));
}
#[test]
fn unsupported_values_report_errors() {
    for args in [
        &["inspect", A, "--fps", "0"][..],
        &["inspect", A, "--target", "4097"],
        &["inspect", A, "--used", "2"],
        &["inspect", A, "--rows", "3"],
        &["inspect", A, "--fps", "2", "--fps", "3"],
        &["inspect", A, "--typo", "2"],
    ] {
        err(args);
    }
}
#[test]
fn rejects_empty_folder() {
    let d = Scratch::new();
    assert!(err(&["inspect", d.path()]).contains("no regular PNG"));
}
#[cfg(unix)]
#[test]
fn refuses_symlinks() {
    let d = Scratch::new();
    let p = d.0.join("1.png");
    std::os::unix::fs::symlink(A, &p).unwrap();
    assert!(err(&["inspect", d.path()]).contains("symlinked"));
    assert!(err(&["inspect", p.to_str().unwrap()]).contains("symlink"));
}
#[test]
fn exports_html_only_to_new_file() {
    let d = Scratch::new();
    let p = d.0.join("studio.html");
    let p = p.to_str().unwrap();
    ok(&["studio", p]);
    let html = fs::read(p).unwrap();
    assert_eq!(html, include_bytes!("../web/index.html"));
    assert!(err(&["studio", p]).contains("cannot create"));
    assert_eq!(html, fs::read(p).unwrap());
    let wrong = Path::new(d.path()).join("wrong.png");
    err(&["studio", wrong.to_str().unwrap()]);
    assert!(!wrong.exists());
}
#[test]
fn inspect_does_not_modify_source() {
    let d = Scratch::new();
    let p = d.0.join("input.png");
    let before = fs::read(A).unwrap();
    fs::write(&p, &before).unwrap();
    ok(&["inspect", p.to_str().unwrap(), "--cols", "6", "--rows", "2"]);
    assert_eq!(before, fs::read(p).unwrap());
}

#[test]
fn compare_padding_advice_names_the_correct_input_option() {
    let args = [
        "compare",
        A,
        B,
        "--old-grid",
        "6x2",
        "--old-row",
        "2",
        "--new-grid",
        "8x2",
        "--new-row",
        "2",
    ];
    for json in [false, true] {
        let mut cmd = args.to_vec();
        if json {
            cmd.push("--json");
        }
        let out = ok(&cmd);
        let (old, new) = out
            .split_once(if json { "\"current\":" } else { "Current:" })
            .unwrap();
        assert!(old.contains("--old-used") && !old.contains("--new-used"));
        assert!(new.contains("--new-used") && !new.contains("--old-used"));
        assert!(!out.contains("set --used "));

        cmd.extend(["--old-used", "5"]);
        let out = ok(&cmd);
        assert!(!out.contains("--old-used") && out.contains("--new-used"));
        cmd.extend(["--new-used", "7"]);
        let out = ok(&cmd);
        assert!(!out.contains("--old-used") && !out.contains("--new-used"));
        if json {
            assert!(out.contains("\"frames\":5") && out.contains("\"frames\":7"));
            assert!(out.contains("\"frame_delta\":2"));
        } else {
            assert!(out.contains("5 frames / 6 slots") && out.contains("7 frames / 8 slots"));
        }
    }
}

#[test]
fn inspect_padding_advice_keeps_its_own_option_and_suppression() {
    let args = ["inspect", A, "--cols", "6"];
    assert!(ok(&args).contains("set --used "));
    let mut explicit = args.to_vec();
    explicit.extend(["--used", "6", "--json"]);
    assert!(ok(&explicit).contains("\"warnings\":[]"));
    assert!(ok(&["inspect", A, "--json"]).contains("\"warnings\":[]"));
}
