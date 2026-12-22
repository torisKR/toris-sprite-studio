"""Offline PNG editor interop: container labels/deflate choices aren't ICC color transforms."""
import argparse
import io
import struct
import tempfile
import zlib
from pathlib import Path

from PIL import Image, ImageCms
from playwright.sync_api import expect, sync_playwright

from frame_editor import ROOT, chunk, non_idat, png


def tagged(data, profile=None, name=b"Studio master", level=0, extra=b""):
    # The fixtures use a normal 13-byte initial IHDR, with color chunks immediately after it.
    iccp = chunk(b"iCCP", name + b"\0\0" + zlib.compress(profile, level)) if profile is not None else b""
    return data[:33] + iccp + extra + data[33:]


def chunk_value(data, name):
    return next(c[8:-4] for c in non_idat(data) if c[4:8] == name)


def rgb_profile():
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def tag_table(profile):
    count = struct.unpack_from(">I", profile, 128)[0]
    return list(struct.iter_unpack(">4sII", profile[132:132 + count * 12]))


def alternate_red_primary(profile):
    # A second real, usable RGB profile, with a different color transform for red.
    out = bytearray(profile)
    off = next(off for name, off, size in tag_table(profile) if name == b"rXYZ")
    assert out[off:off+4] == b"XYZ "
    x = struct.unpack_from(">i", out, off + 8)[0]
    struct.pack_into(">i", out, off + 8, x - 10500)
    out[84:100] = bytes(16)  # Optional ID is unspecified for the generated variant.
    return bytes(out)


def annotated(profile, size):
    # Add a private text tag to the real profile; its RGB transform is unchanged.
    entries = tag_table(profile)
    start = 132 + 12 * len(entries)
    slot = len(profile) + 12
    entries = [(name, off + 12, n) for name, off, n in entries]
    entries.append((b"Tst0", slot, size - slot))
    out = (bytearray(profile[:128]) + struct.pack(">I", len(entries)) +
           b"".join(struct.pack(">4sII", *entry) for entry in entries) + profile[start:] +
           b"text" + bytes(4) + b"N" * (size - slot - 9) + b"\0")
    struct.pack_into(">I", out, 0, size)
    out[84:100] = bytes(16)
    assert len(out) == size
    assert ImageCms.ImageCmsProfile(io.BytesIO(out)).profile.red_colorant == ImageCms.ImageCmsProfile(io.BytesIO(profile)).profile.red_colorant
    return bytes(out)


def open_second_frame(page, sheet_file):
    page.get_by_role("button", name="Import or configure revision sheet").click()
    page.get_by_label("Sprite sheet · PNG").set_input_files(sheet_file)
    page.get_by_label("Layout", exact=True).select_option("grid")
    page.get_by_label("Columns", exact=True).fill("2")
    page.get_by_label("Rows", exact=True).fill("1")
    page.get_by_role("button", name="Apply layout").click()
    expect(page.locator("#importer")).to_be_hidden()
    page.get_by_role("button", name="Revision frame 2", exact=True).click()
    page.get_by_role("button", name="Try a replacement frame in B").click()


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, default=ROOT / "web/index.html")
    ap.add_argument("--binary")
    args = ap.parse_args()
    profile = rgb_profile()
    other = alternate_red_primary(profile)
    red = Image.new("RGB", (1, 1), (233, 67, 34))
    assert ImageCms.profileToProfile(red, io.BytesIO(other), io.BytesIO(profile)).tobytes() != red.tobytes()

    src, rgba = png(26, 11, 31)
    sheet = tagged(src, profile)
    base, pixels = png(13, 11, 81)
    expected = Image.frombytes("RGBA", (26,11), rgba)
    expected.paste(Image.frombytes("RGBA", (13,11), pixels), (13,0))
    assert 0 in pixels[3::4] and 1 in pixels[3::4]

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        original = folder / "sprites.png"
        original.write_bytes(sheet)
        browser = pw.chromium.launch(executable_path=args.binary, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width":390,"height":844})
        errors, remote, downloads = [], [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: remote.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        page.on("download", lambda dl: downloads.append(dl.suggested_filename))
        page.goto(args.html.resolve().as_uri())
        open_second_frame(page, original)
        page.get_by_role("button", name="Prepare original PNG").click()
        with page.expect_download() as download:
            page.get_by_role("link", name="Download original PNG").click()
        frame = folder / "extracted.png"
        download.value.save_as(frame)
        assert chunk_value(frame.read_bytes(), b"iCCP") == chunk_value(sheet, b"iCCP")

        # Re-save an actual extracted image using Pillow’s regular PNG writer, as an artist might.
        edited = folder / "edited.png"
        with Image.open(frame) as canvas:
            assert canvas.size == (13,11) and canvas.info["icc_profile"] == profile
            assert canvas.tobytes() == Image.frombytes("RGBA",(26,11),rgba).crop((13,0,26,11)).tobytes()
            canvas.paste(Image.frombytes("RGBA", (13,11), pixels))
            canvas.save(edited, icc_profile=canvas.info["icc_profile"])
        artist = edited.read_bytes()
        assert chunk_value(artist,b"iCCP") != chunk_value(sheet,b"iCCP")
        with Image.open(io.BytesIO(artist)) as art:
            assert art.info["icc_profile"] == profile and art.tobytes() == pixels

        picker = page.locator("#frame-file")
        button = page.get_by_role("button", name="Download edited sheet")
        error = page.locator("#frame-error")

        def select(data):
            # Unique physical files also allow picking the same basename consecutively.
            if isinstance(data, Path):
                picker.set_input_files(data)
            else:
                picker.set_input_files({"name":"pose.png","mimeType":"image/png","buffer":data})
            page.locator("#frame-download:enabled, #frame-error:not(:empty)").first.wait_for(state="attached")

        def exported(label, data, source=sheet, icc=profile, source_file=original):
            select(data)
            assert button.is_enabled(), f"{label}: {error.inner_text()}"
            with page.expect_download() as event:
                button.focus()
                page.keyboard.press("Enter")
            result = Path(event.value.path()).read_bytes()
            assert event.value.suggested_filename == "sprites.grid.frame-2.edited.png"
            assert non_idat(result) == non_idat(source), label
            wire = chunk_value(result, b"iCCP")
            assert zlib.decompress(wire.split(b"\0", 1)[1][1:]) == icc
            # Pillow intentionally limits metadata inflation to 1 MiB. Verify the independent
            # raw-RGBA oracle separately from the exact ICC/chunk checks, without raising that limit.
            assert result[37:41] == b"iCCP"
            raster = result[:33] + result[33 + len(wire) + 12:]
            with Image.open(io.BytesIO(raster)) as saved:
                assert saved.size == expected.size and saved.tobytes() == expected.tobytes(), label
            assert source_file.read_bytes() == source

        def blocked(label, data, message="color profiles differ"):
            select(data)
            expect(error).to_contain_text(message)
            assert not button.is_enabled(), label

        exported("unchanged container", tagged(base, profile))
        exported("normal external editor save", edited)
        exported("renamed only", tagged(base, profile, b"Copy of master", 0))
        exported("recompressed only", tagged(base, profile, level=9))
        blocked("other RGB primaries, same container name", tagged(base, other))
        blocked("missing embedded color profile", base)
        blocked("unexpected gamma metadata", tagged(base, profile, extra=chunk(b"gAMA", (45455).to_bytes(4,"big"))))
        exported("recovery after mismatch", edited)
        # Compare across multiple decompressor reads, including both sides of the offline cap.
        for n in (4 * 1024 * 1024, 4 * 1024 * 1024 + 4):
            page.keyboard.press("Escape")
            large = annotated(profile, n)
            atlas = tagged(src, large, level=1)
            other_dir = folder / str(n)
            other_dir.mkdir()
            master = other_dir / "sprites.png"
            master.write_bytes(atlas)
            open_second_frame(page, master)
            rewrapped = tagged(base, large, b"Artist copy", 9)
            if n == 4 * 1024 * 1024:
                exported("at comparison limit", rewrapped, atlas, large, master)
            else:
                blocked("above comparison limit", rewrapped, "4 MiB")
                exported("large unchanged container", tagged(base, large, level=1), atlas, large, master)
        assert len(downloads) == 8 and not errors and not remote, (downloads,errors,remote)
        browser.close()
    print("PASS: native extracted pose and 7 edited PNG downloads, including a normal editor save,"
          " a 4 MiB rewrapped profile and a larger byte-identical original. Three color mismatches"
          " and one over-limit rewrap rejected; metadata and every RGBA byte match.")


if __name__ == "__main__":
    run()
