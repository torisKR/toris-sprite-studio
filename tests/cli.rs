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

fn png_chunk(out: &mut Vec<u8>, tag: &[u8; 4], data: &[u8]) {
    out.extend((data.len() as u32).to_be_bytes());
    out.extend(tag);
    out.extend(data);
    let mut crc = !0u32;
    for byte in tag.iter().chain(data) {
        crc ^= u32::from(*byte);
        for _ in 0..8 {
            crc = if crc & 1 == 1 {
                (crc >> 1) ^ 0xedb88320
            } else {
                crc >> 1
            };
        }
    }
    out.extend((!crc).to_be_bytes());
}

// Insert a correctly framed, CRC-valid chunk into a real PNG without
// changing its dimensions or IDAT. The CLI is still not a decoder.
fn with_chunk_before(source: &[u8], before: &[u8; 4], tag: &[u8; 4]) -> Vec<u8> {
    let mut offset = 8;
    while &source[offset + 4..offset + 8] != before {
        let length = u32::from_be_bytes(source[offset..offset + 4].try_into().unwrap()) as usize;
        offset += length + 12;
    }
    let mut png = source[..offset].to_vec();
    png_chunk(&mut png, tag, b"private extension data");
    png.extend_from_slice(&source[offset..]);
    png
}

#[test]
fn rejects_unknown_critical_chunks_without_rejecting_unknown_ancillary_metadata() {
    let d = Scratch::new();
    let p = d.0.join("extension.png");
    let path = p.to_str().unwrap();
    let source = fs::read(A).unwrap();
    let baseline = ok(&["inspect", A, "--cols", "6", "--json"]);

    // Test both public/private names, before and after image data. Only
    // the first byte's ancillary bit determines the unknown-chunk policy.
    for before in [b"IDAT", b"IEND"] {
        for tag in [b"QzQX", b"QZQX"] {
            let bad = with_chunk_before(&source, before, tag);
            fs::write(&p, &bad).unwrap();
            let expected = format!(
                "unsupported critical PNG chunk {}",
                std::str::from_utf8(tag).unwrap()
            );
            for args in [
                vec!["inspect", path, "--json"],
                vec!["inspect", d.path(), "--json"],
                vec!["compare", A, path, "--json"],
                vec!["compare", path, A, "--json"],
            ] {
                let o = run(&args);
                assert_eq!(o.status.code(), Some(2), "{args:?}");
                assert!(o.stdout.is_empty(), "{args:?}");
                let error = String::from_utf8(o.stderr).unwrap();
                assert!(error.contains(&expected), "{error}");
                if args[1] == d.path() {
                    assert!(error.contains("extension.png"), "{error}");
                } else if args[0] == "compare" {
                    assert!(
                        error.contains(if args[1] == A {
                            "second input"
                        } else {
                            "first input"
                        }),
                        "{error}"
                    );
                }
                assert_eq!(fs::read(&p).unwrap(), bad);
            }
        }

        // Unknown ancillary chunks may be public/private or safe/unsafe to
        // copy. This read-only inspector keeps all of those compatible.
        for tag in [b"qzQX", b"qZQX", b"qzQx", b"qZQx"] {
            let good = with_chunk_before(&source, before, tag);
            fs::write(&p, &good).unwrap();
            assert_eq!(ok(&["inspect", path, "--cols", "6", "--json"]), baseline);
            assert!(ok(&["inspect", d.path(), "--json"]).contains("\"frames\":1"));
            assert!(ok(&["compare", A, path, "--json"]).contains("\"frame_delta\":0"));
            assert_eq!(fs::read(&p).unwrap(), good);
        }
    }
}

fn palette_png(color: u8, depth: u8, palettes: &[&[u8]], late: bool) -> Vec<u8> {
    let mut png = b"\x89PNG\r\n\x1a\n".to_vec();
    png_chunk(
        &mut png,
        b"IHDR",
        &[0, 0, 0, 2, 0, 0, 0, 1, depth, color, 0, 0, 0],
    );
    if !late {
        for palette in palettes {
            png_chunk(&mut png, b"PLTE", palette);
        }
    }
    // zlib of [0, 0b01000000]: no filter, two one-bit pixels, indexes 0 and 1.
    png_chunk(&mut png, b"IDAT", &[120, 156, 99, 112, 0, 0, 0, 66, 0, 65]);
    if late {
        for palette in palettes {
            png_chunk(&mut png, b"PLTE", palette);
        }
    }
    png_chunk(&mut png, b"IEND", &[]);
    png
}

#[test]
fn indexed_png_requires_one_valid_palette_before_data() {
    let d = Scratch::new();
    let p = d.0.join("indexed.png");
    let path = p.to_str().unwrap();
    let palette: &[u8] = &[0, 0, 0, 255, 255, 255];
    let good = palette_png(3, 1, &[palette], false);
    fs::write(&p, &good).unwrap();
    let report = ok(&["inspect", path, "--cols", "2", "--json"]);
    assert!(report.contains("\"frames\":2"));
    assert!(report.contains("\"cell_width\":1"));
    assert_eq!(fs::read(&p).unwrap(), good);

    for bad in [
        palette_png(3, 1, &[], false),
        palette_png(3, 1, &[palette], true),
        palette_png(3, 1, &[palette, palette], false),
        palette_png(3, 1, &[&[]], false),
        palette_png(3, 1, &[&[0, 0, 0, 1]], false),
        palette_png(3, 1, &[&[0; 9]], false),
        palette_png(3, 8, &[&[0; 771]], false),
        palette_png(0, 1, &[palette], false),
        palette_png(4, 8, &[palette], false),
    ] {
        fs::write(&p, &bad).unwrap();
        assert!(err(&["inspect", path]).contains("PLTE"));
        assert!(err(&["inspect", d.path()]).contains("indexed.png"));
        let error = err(&["compare", A, path]);
        assert!(error.contains("second input") && error.contains("PLTE"));
        assert_eq!(fs::read(&p).unwrap(), bad);
    }
    fs::write(&p, palette_png(0, 1, &[], false)).unwrap();
    ok(&["inspect", path]); // legitimate grayscale needs no palette

    // Insert a suggested palette into the original truecolor demo without altering its IDAT.
    let mut rgb = fs::read(A).unwrap();
    assert!(matches!(rgb[25], 2 | 6));
    let mut optional = Vec::new();
    png_chunk(&mut optional, b"PLTE", palette);
    rgb.splice(33..33, optional);
    fs::write(&p, rgb).unwrap();
    ok(&["inspect", path]);
}
