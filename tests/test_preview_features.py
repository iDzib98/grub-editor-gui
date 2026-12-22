from pathlib import Path

from grub_editor_gui.core import fonts, grub_entries, icon_manager, pf2_font, pixmap_style


SAMPLE_CFG = """set default=0
set timeout=5
menuentry 'Debian GNU/Linux' --class debian --class gnu-linux --class gnu --class os $menuentry_id_option 'gnulinux-simple-abc' {
    load_video
    insmod gzio
    search --no-floppy --fs-uuid --set=root abc
    linux /boot/vmlinuz-6.1 root=UUID=abc ro
    initrd /boot/initrd.img-6.1
}
submenu 'Advanced options for Debian GNU/Linux' $menuentry_id_option 'gnulinux-advanced-abc' {
    menuentry 'Debian GNU/Linux, with Linux 6.1' --class debian --class gnu-linux --class gnu --class os $menuentry_id_option 'gnulinux-6.1-abc' {
        linux /boot/vmlinuz-6.1 root=UUID=abc ro
    }
}
menuentry 'Windows Boot Manager (on /dev/sda1)' --class windows --class os $menuentry_id_option 'osprober-efi-123' {
    insmod part_gpt
    chainloader /EFI/Microsoft/Boot/bootmgfw.efi
}
"""


def test_parse_grub_cfg_handles_id_option_and_submenus():
    entries = grub_entries.parse_grub_cfg(SAMPLE_CFG)
    assert [e.title for e in entries] == [
        "Debian GNU/Linux",
        "Advanced options for Debian GNU/Linux",
        "Windows Boot Manager (on /dev/sda1)",
    ]
    assert entries[0].classes[:2] == ["debian", "gnu-linux"]
    assert "linux /boot/vmlinuz-6.1" in entries[0].body
    assert len(entries[1].children) == 1
    assert entries[1].children[0].title == "Debian GNU/Linux, with Linux 6.1"
    assert entries[1].body == ""
    assert entries[2].primary_class == "windows"

    flat = grub_entries.flatten_entries(entries)
    assert len(flat) == 4
    assert flat[2][1] == 1  # child depth


def test_generator_and_preview_cfg():
    entries = grub_entries.parse_grub_cfg(SAMPLE_CFG)
    script = grub_entries.build_generator_script(entries)
    assert script.startswith("#!/bin/sh\n")
    assert "cat <<'GRUB_EDITOR_GUI_EOF'\n" in script
    assert "menuentry 'Debian GNU/Linux' --class 'debian'" in script
    assert "set default=" not in script  # must not override /etc/default/grub
    assert "menuentry 'Debian GNU/Linux, with Linux 6.1'" in script

    preview = grub_entries.build_preview_cfg(entries)
    assert preview.startswith("set default=0\nset timeout=5\n")
    assert "Windows Boot Manager" in preview


def test_state_roundtrip():
    entries = grub_entries.parse_grub_cfg(SAMPLE_CFG)
    state = grub_entries.state_from_entries(entries)
    restored = grub_entries.entries_from_state(state)
    assert [e.title for e in restored] == [e.title for e in entries]
    assert restored[1].children[0].body == entries[1].children[0].body


def test_pixmap_style_resolves_nine_slice(tmp_path: Path):
    from gi.repository import GdkPixbuf

    for piece in ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se"):
        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 20, 20)
        pix.fill(0xFFFFFFFF)
        pix.savev(str(tmp_path / f"boot_menu_{piece}.png"), "png", [], [])

    style = pixmap_style.resolve_style(tmp_path, "boot_menu_*.png")
    assert style.has_full_nine()
    assert style.corner_w == 20 and style.corner_h == 20
    assert (style.left_pad, style.top_pad, style.right_pad, style.bottom_pad) == (20, 20, 20, 20)

    empty = pixmap_style.resolve_style(tmp_path, "missing_*.png")
    assert not empty.found


def test_pixmap_style_paints_nine_slice_assets(tmp_path: Path):
    import cairo
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    colors = {
        "nw": 0xFF0000FF,
        "n": 0xFF0000FF,
        "ne": 0xFF0000FF,
        "w": 0x00FF00FF,
        "c": 0x0000FFFF,
        "e": 0x00FF00FF,
        "sw": 0xFF0000FF,
        "s": 0xFF0000FF,
        "se": 0xFF0000FF,
    }
    for piece, color in colors.items():
        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 8, 8)
        pix.fill(color)
        pix.savev(str(tmp_path / f"box_{piece}.png"), "png", [], [])

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 80)
    cr = cairo.Context(surface)
    style = pixmap_style.resolve_style(tmp_path, "box_*.png")
    assert pixmap_style.draw_style(cr, style, 10, 10, 80, 60)
    surface.write_to_png(str(tmp_path / "render.png"))

    rendered = GdkPixbuf.Pixbuf.new_from_file(str(tmp_path / "render.png"))
    pixels = rendered.get_pixels()
    stride = rendered.get_rowstride()
    channels = rendered.get_n_channels()

    def pixel(x, y):
        i = y * stride + x * channels
        return tuple(pixels[i : i + 3])

    assert pixel(50, 40) == (0, 0, 255)  # center image
    assert pixel(10, 10) == (255, 0, 0)  # corner image
    assert pixel(10, 40) == (0, 255, 0)  # side image


def test_pixmap_style_paints_vertical_three_slice_thumb(tmp_path: Path):
    import cairo
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    for piece, color in (("n", 0xFF0000FF), ("c", 0x00FF00FF), ("s", 0x0000FFFF)):
        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 12, 8)
        pix.fill(color)
        pix.savev(str(tmp_path / f"slider_{piece}.png"), "png", [], [])

    style = pixmap_style.resolve_style(tmp_path, "slider_*.png")
    assert set(style.pieces) == {"n", "c", "s"}

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 40, 80)
    cr = cairo.Context(surface)
    assert pixmap_style.draw_style(cr, style, 5, 5, 30, 70)
    surface.write_to_png(str(tmp_path / "thumb.png"))

    rendered = GdkPixbuf.Pixbuf.new_from_file(str(tmp_path / "thumb.png"))
    pixels = rendered.get_pixels()
    stride = rendered.get_rowstride()
    channels = rendered.get_n_channels()

    def pixel(x, y):
        i = y * stride + x * channels
        return tuple(pixels[i : i + 3])

    assert pixel(20, 6) == (255, 0, 0)  # fixed-height top slice
    assert pixel(20, 40) == (0, 255, 0)  # stretched center slice
    assert pixel(20, 74) == (0, 0, 255)  # fixed-height bottom slice


def test_pf2_font_reads_metrics_and_draws_bitmap_glyph(tmp_path: Path):
    import cairo
    import struct

    def section(tag: bytes, payload: bytes) -> bytes:
        return tag + struct.pack(">I", len(payload)) + payload

    def glyph(width, height, xoff, yoff, advance, bits):
        return struct.pack(">HHhhh", width, height, xoff, yoff, advance) + bits

    # A tiny 3x3 'A' and a zero-area space glyph.
    glyph_a = glyph(3, 3, 0, 0, 4, bytes((0x57, 0x80)))
    glyph_space = glyph(0, 0, 0, 0, 2, b"")
    metadata = b"".join(
        (
            section(b"FILE", b"PFF2"),
            section(b"NAME", b"Test Regular 6\0"),
            section(b"FAMI", b"Test\0"),
            section(b"PTSZ", struct.pack(">H", 6)),
            section(b"MAXW", struct.pack(">H", 3)),
            section(b"MAXH", struct.pack(">H", 5)),
            section(b"ASCE", struct.pack(">H", 4)),
            section(b"DESC", struct.pack(">H", 1)),
        )
    )
    chix_payload_size = 18
    first_glyph_offset = len(metadata) + 8 + chix_payload_size + 8
    chix = (
        struct.pack(">IBI", ord("A"), 0, first_glyph_offset)
        + struct.pack(">IBI", ord(" "), 0, first_glyph_offset + len(glyph_a))
    )
    font_data = (
        metadata
        + section(b"CHIX", chix)
        + b"DATA"
        + struct.pack(">I", 0xFFFFFFFF)
        + glyph_a
        + glyph_space
    )
    font_path = tmp_path / "test.pf2"
    font_path.write_bytes(font_data)
    (tmp_path / "z-fallback.pf2").write_bytes(font_data)

    font = pf2_font.find_font(tmp_path, "Test Regular 6")
    assert font is not None
    fallback = pf2_font.find_font(tmp_path, "Missing Font 12")
    assert fallback is not None and fallback.path.name == "z-fallback.pf2"
    assert (font.ascent, font.descent, font.line_height) == (4, 1, 6)
    assert font.text_width("A A") == 10
    assert font.glyph(ord("A")).advance == 4
    assert font.glyph(ord(" ")).width == 0

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 12, 12)
    cr = cairo.Context(surface)
    font.draw_text(cr, "A", 2, 8, (1, 1, 1, 1))
    surface.write_to_png(str(tmp_path / "pf2-render.png"))
    from gi.repository import GdkPixbuf

    rendered = GdkPixbuf.Pixbuf.new_from_file(str(tmp_path / "pf2-render.png"))
    pixels = rendered.get_pixels()
    stride = rendered.get_rowstride()
    channels = rendered.get_n_channels()

    def pixel(x, y):
        i = y * stride + x * channels
        return tuple(pixels[i : i + 3])

    assert pixel(3, 5) == (255, 255, 255)
    assert pixel(2, 5) == (0, 0, 0)


def test_fonts_pixel_size_and_family(tmp_path: Path):
    (tmp_path / "DejaVuSans-Regular-14.pf2").write_bytes(b"")
    family, px, weight, slant = fonts.parse_grub_font("DejaVu Sans Regular 16", tmp_path)
    assert family == "DejaVu Sans"
    assert px == 16
    assert int(weight) == 400

    _, px2, _, _ = fonts.parse_grub_font("DejaVu Sans Regular", tmp_path)
    assert px2 == 14


def test_icon_manager_png_svg_and_rename(tmp_path: Path):
    from gi.repository import GdkPixbuf

    pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 32, 32)
    pix.fill(0x3366CCFF)
    src = tmp_path / "debian.png"
    pix.savev(str(src), "png", [], [])

    svg = tmp_path / "windows.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#00f"/></svg>')

    dest = icon_manager.add_icon(tmp_path, src, "debian")
    assert dest == tmp_path / "icons" / "debian.png"
    icon_manager.add_icon(tmp_path, svg, "windows", size=32)
    assert (tmp_path / "icons" / "windows.png").is_file()

    names = {i.name for i in icon_manager.list_icons(tmp_path)}
    assert names == {"debian", "windows"}
    assert icon_manager.icon_for_class(tmp_path, "windows") == tmp_path / "icons" / "windows.png"
    assert icon_manager.icon_for_class(tmp_path, "unknownentry") is None

    icon_manager.rename_icon(tmp_path, "windows", "win11")
    assert "win11" in {i.name for i in icon_manager.list_icons(tmp_path)}
    icon_manager.set_default_icon(tmp_path, tmp_path / "icons" / "win11.png")
    assert (tmp_path / "icons" / "unknown.png").is_file()
    assert icon_manager.icon_for_class(tmp_path, "unknownentry") == tmp_path / "icons" / "unknown.png"

    icon_manager.delete_icon(tmp_path, "win11")
    assert "win11" not in {i.name for i in icon_manager.list_icons(tmp_path)}

    try:
        icon_manager.sanitize_class("../bad")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for invalid class name")
