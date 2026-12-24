//! Offline geometry, frame planning and PNG-container inspection.
//! Inspection checks dimensions, chunk boundaries and CRCs, not decoded pixels.
#![forbid(unsafe_code)]
use std::{
    cmp::Ordering,
    fs,
    io::{self, Read},
    path::{Path, PathBuf},
};
pub const MAX_FRAMES: u32 = 4096;
pub const MAX_FPS: u32 = 120;
const MAX_FILE: u64 = 64 * 1024 * 1024;
const MAX_FOLDER: u64 = 256 * 1024 * 1024;
const MAX_ENTRIES: usize = 16384;
type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Grid {
    pub cols: u32,
    pub rows: u32,
}

impl Grid {
    /// Number of spatial slots, independent of occupied pixels or playback speed.
    pub fn capacity(self) -> Result<u32> {
        self.cols
            .checked_mul(self.rows)
            .filter(|&n| (1..=MAX_FRAMES).contains(&n))
            .ok_or_else(|| format!("grid must have between 1 and {MAX_FRAMES} slots"))
    }
    pub fn cell(self, width: u32, height: u32) -> Result<(u32, u32)> {
        self.capacity()?;
        if width == 0 || height == 0 || width % self.cols != 0 || height % self.rows != 0 {
            return Err(format!(
                "{width}x{height} is not evenly divisible by grid {}x{}",
                self.cols, self.rows
            ));
        }
        Ok((width / self.cols, height / self.rows))
    }
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Plan {
    pub capacity: u32,
    pub used: u32,
    pub target: u32,
    pub fps: u32,
}
impl Plan {
    pub fn new(capacity: u32, used: u32, target: Option<u32>, fps: u32) -> Result<Self> {
        if !(1..=MAX_FRAMES).contains(&capacity) || used == 0 || used > capacity {
            return Err("used frames must be in 1..=capacity (capacity at most 4096)".into());
        }
        let target = target.unwrap_or(used);
        if !(1..=MAX_FRAMES).contains(&target) {
            return Err("target must be 1..=4096".into());
        }
        if !(1..=MAX_FPS).contains(&fps) {
            return Err("fps must be 1..=120".into());
        }
        Ok(Self {
            capacity,
            used,
            target,
            fps,
        })
    }
    pub fn seconds(&self) -> f64 {
        self.used as f64 / self.fps as f64
    }
    pub fn target_seconds(&self) -> f64 {
        self.target as f64 / self.fps as f64
    }
    pub fn remaining(&self) -> u32 {
        self.target.saturating_sub(self.used)
    }
}

/// Compares runs of ASCII digits by their numeric value (without integer overflow).
/// Ties break on run length; all other bytes are case-sensitive.
pub fn natural_order(a: &str, b: &str) -> Ordering {
    fn digits(v: &[u8], i: usize) -> (usize, usize) {
        let mut j = i;
        while j < v.len() && v[j].is_ascii_digit() {
            j += 1;
        }
        let mut k = i;
        while k < j && v[k] == b'0' {
            k += 1;
        }
        (j, k)
    }
    let (a, b) = (a.as_bytes(), b.as_bytes());
    let (mut i, mut j) = (0, 0);
    while i < a.len() && j < b.len() {
        if a[i].is_ascii_digit() && b[j].is_ascii_digit() {
            let (ai, asig) = digits(a, i);
            let (bj, bsig) = digits(b, j);
            let cmp = (ai - asig)
                .cmp(&(bj - bsig))
                .then_with(|| a[asig..ai].cmp(&b[bsig..bj]))
                .then_with(|| (ai - i).cmp(&(bj - j)));
            if cmp != Ordering::Equal {
                return cmp;
            }
            i = ai;
            j = bj;
        } else {
            let cmp = a[i].cmp(&b[j]);
            if cmp != Ordering::Equal {
                return cmp;
            }
            i += 1;
            j += 1;
        }
    }
    (a.len() - i).cmp(&(b.len() - j))
}

const fn crc_table() -> [u32; 256] {
    let mut t = [0; 256];
    let mut i = 0;
    while i < 256 {
        let mut x = i as u32;
        let mut n = 0;
        while n < 8 {
            x = if x & 1 == 0 {
                x >> 1
            } else {
                0xedb88320 ^ (x >> 1)
            };
            n += 1;
        }
        t[i] = x;
        i += 1;
    }
    t
}
const CRC: [u32; 256] = crc_table();
fn crc_add(mut v: u32, b: &[u8]) -> u32 {
    for &x in b {
        v = CRC[((v ^ u32::from(x)) & 255) as usize] ^ (v >> 8);
    }
    v
}
fn word(bytes: &[u8]) -> u32 {
    u32::from_be_bytes([bytes[0], bytes[1], bytes[2], bytes[3]])
}
fn exact<R: Read>(r: &mut R, b: &mut [u8]) -> Result<()> {
    r.read_exact(b)
        .map_err(|e| format!("incomplete or unreadable PNG: {e}"))
}

/// Verify the static PNG envelope without inflating IDAT or rendering the file.
/// Reject animated inputs; each frame-file input represents exactly one image.
pub fn png_size<R: Read>(reader: R) -> Result<(u32, u32)> {
    let mut r = reader.take(MAX_FILE + 1);
    let mut buf = [0u8; 8192];
    exact(&mut r, &mut buf[..8])?;
    if &buf[..8] != b"\x89PNG\r\n\x1a\n" {
        return Err("not a PNG file".into());
    }
    let mut wh = None;
    let mut color_type = 0;
    let mut bit_depth = 0;
    let mut palette_seen = false;
    let mut idat = false;
    let mut idat_done = false;
    let mut idat_bytes = 0u64;
    let mut parts = 0u32;
    loop {
        parts += 1;
        if parts > 65536 {
            return Err("too many PNG chunks".into());
        }
        let mut header = [0u8; 8];
        exact(&mut r, &mut header)?;
        let size = word(&header[..4]) as usize;
        let tag = &header[4..8];
        if !tag.iter().all(u8::is_ascii_alphabetic) || size as u64 + 4 >= r.limit() {
            return Err("invalid PNG chunk or 64 MiB size limit exceeded".into());
        }
        if wh.is_none() && tag != b"IHDR" {
            return Err("PNG must begin with IHDR".into());
        }
        if tag == b"IHDR" && (wh.is_some() || size != 13) {
            return Err("invalid PNG IHDR".into());
        }
        if matches!(tag, b"acTL" | b"fcTL" | b"fdAT") {
            return Err("animated PNG is not a static sheet; export frames or a sheet".into());
        }
        // Unrecognized critical chunks may change how image data must be
        // interpreted. Do not report such a container as a supported sheet.
        // Ancillary chunks remain accepted subject to size/order/CRC checks.
        if tag[0].is_ascii_uppercase() && !matches!(tag, b"IHDR" | b"PLTE" | b"IDAT" | b"IEND") {
            return Err(format!(
                "unsupported critical PNG chunk {}; re-export as a static PNG",
                String::from_utf8_lossy(tag)
            ));
        }
        if tag == b"PLTE" {
            // PNG requires a single palette before image data for indexed color,
            // permits a suggested palette for truecolor, and forbids it for greyscale.
            if palette_seen || idat || matches!(color_type, 0 | 4) {
                return Err("unexpected or misplaced PNG palette (PLTE)".into());
            }
            if size == 0
                || size % 3 != 0
                || size / 3 > 256
                || (color_type == 3 && size / 3 > (1usize << bit_depth))
            {
                return Err("invalid PNG palette (PLTE) size".into());
            }
            palette_seen = true;
        }
        if tag == b"IDAT" {
            if color_type == 3 && !palette_seen {
                return Err("indexed-color PNG missing palette (PLTE) before IDAT".into());
            }
            if idat_done {
                return Err("nonconsecutive IDAT".into());
            }
            idat = true;
            idat_bytes += size as u64;
        } else if idat {
            idat_done = true;
        }
        let mut crc = crc_add(!0, tag);
        let mut left = size;
        while left > 0 {
            let n = left.min(buf.len());
            exact(&mut r, &mut buf[..n])?;
            crc = crc_add(crc, &buf[..n]);
            left -= n;
            if tag == b"IHDR" {
                let w = word(&buf[..4]);
                let h = word(&buf[4..8]);
                let depth_ok = match buf[9] {
                    0 => matches!(buf[8], 1 | 2 | 4 | 8 | 16),
                    2 | 4 | 6 => matches!(buf[8], 8 | 16),
                    3 => matches!(buf[8], 1 | 2 | 4 | 8),
                    _ => false,
                };
                if w == 0
                    || h == 0
                    || w > i32::MAX as u32
                    || h > i32::MAX as u32
                    || !depth_ok
                    || buf[10] != 0
                    || buf[11] != 0
                    || buf[12] > 1
                {
                    return Err("invalid PNG dimensions or header fields".into());
                }
                color_type = buf[9];
                bit_depth = buf[8];
                wh = Some((w, h));
            }
        }
        exact(&mut r, &mut buf[..4])?;
        if word(&buf[..4]) != !crc {
            return Err("PNG chunk checksum mismatch".into());
        }
        if tag == b"IEND" {
            if size != 0 || idat_bytes == 0 {
                return Err("PNG missing image data or invalid end chunk".into());
            }
            if r.read(&mut buf[..1]).map_err(|e| e.to_string())? != 0 {
                return Err("unexpected bytes after PNG end".into());
            }
            return wh.ok_or_else(|| "PNG missing IHDR".into());
        }
    }
}

#[derive(Debug)]
pub struct Report {
    pub row: Option<u32>,
    pub source_kind: &'static str,
    pub cell: (u32, u32),
    pub grid: Option<Grid>,
    pub plan: Plan,
    pub frame_files: Vec<String>,
    pub warnings: Vec<String>,
}
#[derive(Clone, Copy, Default)]
pub struct Options {
    pub row: Option<u32>,
    pub grid: Option<Grid>,
    pub used: Option<u32>,
    pub fps: Option<u32>,
    pub target: Option<u32>,
}
fn ioerr(e: io::Error) -> String {
    e.to_string()
}
fn image_size(p: &Path) -> Result<(u32, u32)> {
    let f = fs::File::open(p).map_err(ioerr)?;
    if f.metadata().map_err(ioerr)?.len() > MAX_FILE {
        return Err("PNG exceeds 64 MiB limit".into());
    }
    png_size(io::BufReader::new(f))
}
pub fn inspect(path: &Path, options: Options) -> Result<Report> {
    inspect_with_used_option(path, options, "--used")
}

/// Inspect the same data, naming the caller's used-frame option in padding advice.
/// The label affects warnings only, not geometry, counting, or input validation.
pub fn inspect_with_used_option(
    path: &Path,
    options: Options,
    used_option: &str,
) -> Result<Report> {
    let meta = fs::symlink_metadata(path).map_err(ioerr)?;
    let fps = options.fps.unwrap_or(12);
    let mut warnings = Vec::new();
    let (kind, grid, cell, capacity, names) = if meta.is_dir() {
        if options.row.is_some() || options.grid.is_some() || options.used.is_some() {
            return Err("grid, row and used options apply only to a sheet, not a folder".into());
        }
        let mut paths: Vec<(String, PathBuf)> = Vec::new();
        let mut bytes = 0u64;
        for (index, entry) in fs::read_dir(path).map_err(ioerr)?.enumerate() {
            if index >= MAX_ENTRIES {
                return Err("folder exceeds 16384-entry scan limit".into());
            }
            let entry = entry.map_err(ioerr)?;
            let p = entry.path();
            if !p.extension().is_some_and(|e| e.eq_ignore_ascii_case("png")) {
                continue;
            }
            let ty = entry.file_type().map_err(ioerr)?;
            if ty.is_symlink() {
                return Err("symlinked frame not accepted; select regular PNG files".into());
            }
            if !ty.is_file() {
                continue;
            }
            if paths.len() >= MAX_FRAMES as usize {
                return Err("folder exceeds 4096-frame limit".into());
            }
            let len = entry.metadata().map_err(ioerr)?.len();
            if len > MAX_FILE {
                return Err("PNG exceeds 64 MiB limit".into());
            }
            bytes += len;
            if bytes > MAX_FOLDER {
                return Err("folder exceeds 256 MiB total PNG size limit".into());
            }
            paths.push((
                entry
                    .file_name()
                    .into_string()
                    .map_err(|_| "frame filenames must be UTF-8")?,
                p,
            ));
        }
        paths.sort_by(|a, b| natural_order(&a.0, &b.0));
        if paths.is_empty() {
            return Err("no regular PNG frames in the selected folder".into());
        }
        let mut dims = None;
        for (name, p) in &paths {
            let wh = image_size(p).map_err(|e| format!("{name}: {e}"))?;
            if dims.is_some_and(|first| first != wh) {
                return Err(format!(
                    "frame {name} is {}x{}; folder frames must share dimensions",
                    wh.0, wh.1
                ));
            }
            dims = Some(wh);
        }
        let capacity = paths.len() as u32;
        (
            "folder",
            None,
            dims.unwrap(),
            capacity,
            paths.into_iter().map(|(n, _)| n).collect(),
        )
    } else if meta.is_file() {
        let (w, h) = image_size(path)?;
        let grid = options.grid.unwrap_or(Grid { cols: 1, rows: 1 });
        let mut capacity = grid.capacity()?;
        if let Some(row) = options.row {
            if !(1..=grid.rows).contains(&row) {
                return Err("row is 1-based and must be within grid rows".into());
            }
            capacity = grid.cols;
        }
        let cell = grid.cell(w, h)?;
        if options.used.is_none() && capacity > 1 {
            warnings.push(format!("All selected slots counted; set {used_option} if trailing cells are padding. Blankness is not inferred."));
        }
        ("sheet", Some(grid), cell, capacity, Vec::new())
    } else {
        return Err(
            "select a regular PNG file or a local frame folder, not a symlink or special file"
                .into(),
        );
    };
    let plan = Plan::new(
        capacity,
        options.used.unwrap_or(capacity),
        options.target,
        fps,
    )?;
    if kind == "sheet" && plan.target > capacity {
        warnings.push(format!(
            "Target requires {} more slots than the selected layout has.",
            plan.target - capacity
        ));
    }
    Ok(Report {
        source_kind: kind,
        row: options.row,
        cell,
        grid,
        plan,
        frame_files: names,
        warnings,
    })
}

pub fn json_string(s: &str) -> String {
    use std::fmt::Write;
    let mut out = String::from("\"");
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c < ' ' => {
                write!(out, "\\u{:04x}", c as u32).unwrap();
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}
impl Report {
    pub fn json(&self) -> String {
        let p = &self.plan;
        let strs = |v: &[String]| {
            v.iter()
                .map(|s| json_string(s))
                .collect::<Vec<_>>()
                .join(",")
        };
        let grid = self
            .grid
            .map(|g| format!("{{\"cols\":{},\"rows\":{}}}", g.cols, g.rows))
            .unwrap_or_else(|| "null".into());
        let row = self
            .row
            .map(|x| x.to_string())
            .unwrap_or_else(|| "null".into());
        format!("{{\"kind\":\"{}\",\"grid\":{},\"row\":{},\"cell_width\":{},\"cell_height\":{},\"capacity\":{},\"frames\":{},\"target\":{},\"remaining\":{},\"fps\":{},\"seconds\":{:.6},\"target_seconds\":{:.6},\"frame_files\":[{}],\"warnings\":[{}]}}",self.source_kind,grid,row,self.cell.0,self.cell.1,p.capacity,p.used,p.target,p.remaining(),p.fps,p.seconds(),p.target_seconds(),strs(&self.frame_files),strs(&self.warnings))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const IMAGE: &[u8] = include_bytes!("../examples/lantern-fox/lantern-fox-a.png");
    #[test]
    fn decodes_dimensions_of_original_sheet() {
        assert_eq!(png_size(IMAGE).unwrap(), (384, 128));
    }
    #[test]
    fn rejects_unknown_files() {
        assert!(png_size(b"notpng123".as_slice()).is_err());
    }
    #[test]
    fn rejects_truncation() {
        for n in [0, 7, 8, 21, 35, IMAGE.len() - 1] {
            assert!(png_size(&IMAGE[..n]).is_err());
        }
    }
    #[test]
    fn rejects_bad_crc() {
        let mut b = IMAGE.to_vec();
        b[22] ^= 1;
        assert!(png_size(&b[..]).unwrap_err().contains("checksum"));
    }
    #[test]
    fn rejects_trailing_data() {
        let mut b = IMAGE.to_vec();
        b.push(0);
        assert!(png_size(&b[..]).is_err());
    }
    #[test]
    fn rejects_apng() {
        let mut b = IMAGE.to_vec();
        b.splice(
            33..33,
            [
                0, 0, 0, 8, b'a', b'c', b'T', b'L', 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0,
            ],
        );
        assert!(png_size(&b[..]).unwrap_err().contains("animated PNG"));
    }
    #[test]
    fn rejects_large_or_empty_grids() {
        for (c, r) in [(0, 1), (1, 0), (1, 4097), (u32::MAX, u32::MAX)] {
            assert!(Grid { cols: c, rows: r }.capacity().is_err());
        }
    }
    #[test]
    fn cell_geometry() {
        let g = Grid { cols: 6, rows: 2 };
        assert_eq!(g.cell(384, 128).unwrap(), (64, 64));
        for (w, h) in [(385, 128), (384, 129), (0, 10)] {
            assert!(g.cell(w, h).is_err());
        }
    }
    #[test]
    fn frame_budget_not_capability_prediction() {
        let p = Plan::new(8, 6, Some(16), 12).unwrap();
        assert_eq!((p.remaining(), p.seconds()), (10, 0.5));
        assert!((p.target_seconds() - 16.0 / 12.0).abs() < 1e-10);
    }
    #[test]
    fn over_target_is_valid() {
        assert_eq!(Plan::new(8, 8, Some(4), 12).unwrap().remaining(), 0);
    }
    #[test]
    fn rejects_out_of_range_input() {
        for (c, u, t, f) in [
            (0, 0, 1, 12),
            (9, 0, 2, 12),
            (3, 4, 4, 12),
            (3, 1, 0, 12),
            (3, 1, 4097, 12),
            (3, 1, 2, 0),
            (3, 1, 2, 121),
        ] {
            assert!(Plan::new(c, u, Some(t), f).is_err());
        }
    }
    #[test]
    fn natural_numbers_with_ties() {
        let mut v = ["r10", "r0002", "r02", "r2", "r1", "r10n2", "r10n1"];
        v.sort_by(|a, b| natural_order(a, b));
        assert_eq!(v, ["r1", "r2", "r02", "r0002", "r10", "r10n1", "r10n2"]);
    }
    #[test]
    fn natural_order_handles_long_numbers() {
        assert!(natural_order(&("9".repeat(500)), &("1".to_owned() + &"0".repeat(500))).is_lt());
    }
    #[test]
    fn json_string_handles_controls() {
        assert_eq!(
            json_string("a\u{1} 한글\n\"b\\"),
            "\"a\\u0001 한글\\n\\\"b\\\\\""
        );
    }
    fn fixture() -> &'static Path {
        Path::new(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/examples/lantern-fox/lantern-fox-a.png"
        ))
    }
    #[test]
    fn explicit_row_metadata() {
        let r = inspect(
            fixture(),
            Options {
                grid: Some(Grid { cols: 6, rows: 2 }),
                row: Some(2),
                target: Some(12),
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!(
            (
                r.row,
                r.plan.used,
                r.plan.capacity,
                r.plan.remaining(),
                r.cell
            ),
            (Some(2), 6, 6, 6, (64, 64))
        );
        assert!(r.json().contains("\"row\":2"));
        assert_eq!(r.warnings.len(), 2);
    }
    #[test]
    fn explicit_used_means_contiguous_trailing_pad() {
        let r = inspect(
            fixture(),
            Options {
                grid: Some(Grid { cols: 6, rows: 2 }),
                used: Some(10),
                ..Options::default()
            },
        )
        .unwrap();
        assert_eq!((r.plan.used, r.plan.capacity), (10, 12));
        assert!(r.warnings.is_empty());
    }
    #[test]
    fn invalid_row_is_an_error() {
        let opt = |row| Options {
            grid: Some(Grid { cols: 6, rows: 2 }),
            row: Some(row),
            ..Options::default()
        };
        assert!(inspect(fixture(), opt(0)).is_err());
        assert!(inspect(fixture(), opt(3)).is_err());
    }
}
