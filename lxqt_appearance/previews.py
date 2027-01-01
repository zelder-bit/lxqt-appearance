"""Live visual preview renderers for labwc titlebars, palettes, icons, Xcursors, and desktop mockup."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .config import AppearanceState, qt_font_to_display  # noqa: E402
from .discovery import LabwcThemeInfo, LxqtThemeInfo  # noqa: E402


def hex_to_rgb(color: str) -> Tuple[float, float, float]:
    c = color.strip().lstrip("#")
    if len(c) < 6:
        return (0.5, 0.5, 0.5)
    try:
        return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0)
    except ValueError:
        return (0.5, 0.5, 0.5)


def rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -1.5707963, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, 1.5707963)
    cr.arc(x + r, y + h - r, r, 1.5707963, 3.1415926)
    cr.arc(x + r, y + r, r, 3.1415926, 4.7123889)
    cr.close_path()


# ---------------------------------------------------------------------------
# Pure-Python Xcursor binary parser -> Gdk.Texture
# ---------------------------------------------------------------------------

_XCURSOR_CACHE: Dict[Tuple[str, int], Optional[Gdk.Texture]] = {}

SAMPLE_CURSORS = [
    ("left_ptr", "default", "arrow"),
    ("hand2", "pointer", "hand1", "pointing_hand"),
    ("xterm", "text", "ibeam"),
    ("watch", "wait", "left_ptr_watch", "progress"),
]


def load_xcursor_texture(cursors_dir: Path, names: Tuple[str, ...], target_size: int = 28) -> Optional[Gdk.Texture]:
    """Parse a binary Xcursor file and return a Gdk.Texture of the closest size."""
    cursor_file: Optional[Path] = None
    for n in names:
        cand = cursors_dir / n
        if cand.exists():
            cursor_file = cand
            break
    if cursor_file is None:
        return None

    key = (str(cursor_file.resolve()), target_size)
    if key in _XCURSOR_CACHE:
        return _XCURSOR_CACHE[key]

    tex: Optional[Gdk.Texture] = None
    try:
        data = cursor_file.read_bytes()
        if len(data) < 16 or data[:4] != b"Xcur":
            _XCURSOR_CACHE[key] = None
            return None
        header_size, _ver, ntoc = struct.unpack_from("<III", data, 4)
        # TOC entries: (type, subtype=nominal_size, position)
        best_pos = None
        best_diff = 10**9
        off = header_size
        for _ in range(min(ntoc, 256)):
            if off + 12 > len(data):
                break
            ctype, subtype, pos = struct.unpack_from("<III", data, off)
            off += 12
            if ctype == 0xFFFD0002:  # XCURSOR_IMAGE_TYPE
                diff = abs(subtype - target_size)
                if diff < best_diff:
                    best_diff = diff
                    best_pos = pos

        if best_pos is not None and best_pos + 36 <= len(data):
            _ch_hdr, _ct, _st, _cv, w, h, _xhot, _yhot, _delay = struct.unpack_from(
                "<IIIIIIIII", data, best_pos
            )
            px_off = best_pos + 36
            nbytes = w * h * 4
            if 0 < w <= 256 and 0 < h <= 256 and px_off + nbytes <= len(data):
                # Xcursor pixels are premultiplied BGRA little-endian (same as Cairo ARGB32)
                raw = bytearray(data[px_off : px_off + nbytes])
                # Convert premultiplied BGRA -> straight RGBA for GdkPixbuf
                rgba = bytearray(nbytes)
                for i in range(0, nbytes, 4):
                    b, g, r, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
                    if a == 0:
                        rgba[i] = rgba[i + 1] = rgba[i + 2] = rgba[i + 3] = 0
                    elif a == 255:
                        rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3] = r, g, b, 255
                    else:
                        rgba[i] = min(255, (r * 255) // a)
                        rgba[i + 1] = min(255, (g * 255) // a)
                        rgba[i + 2] = min(255, (b * 255) // a)
                        rgba[i + 3] = a
                gbytes = GLib.Bytes.new(bytes(rgba))
                pb = GdkPixbuf.Pixbuf.new_from_bytes(
                    gbytes, GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4
                )
                if max(w, h) != target_size:
                    scale = target_size / float(max(w, h))
                    nw = max(1, int(round(w * scale)))
                    nh = max(1, int(round(h * scale)))
                    pb = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
                tex = Gdk.Texture.new_for_pixbuf(pb)
    except Exception:
        tex = None

    _XCURSOR_CACHE[key] = tex
    return tex


# ---------------------------------------------------------------------------
# Fast icon theme sample lookup -> file paths
# ---------------------------------------------------------------------------

SAMPLE_ICON_NAMES = [
    ("folder", "inode-directory"),
    ("user-home", "go-home"),
    ("utilities-terminal", "terminal"),
    ("web-browser", "internet-web-browser", "firefox"),
    ("preferences-system", "preferences-desktop"),
    ("text-x-generic", "document-edit"),
]

_ICON_PATH_CACHE: Dict[str, List[Optional[Path]]] = {}


def find_sample_icons(theme_dir: Path) -> List[Optional[Path]]:
    key = str(theme_dir)
    if key in _ICON_PATH_CACHE:
        return _ICON_PATH_CACHE[key]

    # Prefer common size directories in fast order
    size_prefs = [
        "48x48", "32x32", "24x24", "22x22", "64x64", "scalable", "16x16",
        "apps/48", "places/48", "categories/48", "mimetypes/48",
        "apps/32", "places/32", "apps/24", "places/24", "apps/scalable", "places/scalable",
    ]
    subcats = ["places", "apps", "categories", "mimetypes", "actions", "status", "devices", ""]

    candidates_dirs: List[Path] = []
    for sp in size_prefs:
        base = theme_dir / sp
        if base.is_dir():
            for sc in subcats:
                c = base / sc if sc else base
                if c.is_dir():
                    candidates_dirs.append(c)

    # Also check top-level categories like places/scalable or 48/places
    if not candidates_dirs:
        for child in sorted(theme_dir.iterdir()):
            if child.is_dir():
                candidates_dirs.append(child)
                for grand in sorted(child.iterdir())[:12]:
                    if grand.is_dir():
                        candidates_dirs.append(grand)

    results: List[Optional[Path]] = []
    exts = (".svg", ".png", ".xpm")
    for aliases in SAMPLE_ICON_NAMES:
        found: Optional[Path] = None
        for d in candidates_dirs:
            for alias in aliases:
                for ext in exts:
                    f = d / f"{alias}{ext}"
                    if f.is_file():
                        found = f
                        break
                if found:
                    break
            if found:
                break
        results.append(found)

    _ICON_PATH_CACHE[key] = results
    return results


def load_icon_texture(path: Path, size: int = 28) -> Optional[Gdk.Texture]:
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True)
        return Gdk.Texture.new_for_pixbuf(pb)
    except Exception:
        return None


def load_wallpaper_thumbnail(path: Path, width: int = 180, height: int = 104) -> Optional[Gdk.Texture]:
    """Load an image scaled and center-cropped to a crisp 16:9 thumbnail."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width * 2, height * 2, True)
        pw, ph = pb.get_width(), pb.get_height()
        if pw <= 0 or ph <= 0:
            return None
        scale = max(width / float(pw), height / float(ph))
        sw = max(width, int(round(pw * scale)))
        sh = max(height, int(round(ph * scale)))
        scaled = pb.scale_simple(sw, sh, GdkPixbuf.InterpType.BILINEAR)
        x0 = max(0, (sw - width) // 2)
        y0 = max(0, (sh - height) // 2)
        cropped = scaled.new_subpixbuf(x0, y0, min(width, sw - x0), min(height, sh - y0))
        return Gdk.Texture.new_for_pixbuf(cropped)
    except Exception:
        return None


class LoginScreenPreview(Gtk.DrawingArea):
    """Live LightDM login screen mockup with the chosen background image or solid color."""

    def __init__(self, bg_getter):
        super().__init__()
        self._bg_getter = bg_getter
        self._cached_path: Optional[str] = None
        self._cached_pb: Optional[GdkPixbuf.Pixbuf] = None
        self.set_content_height(220)
        self.set_hexpand(True)
        self.set_draw_func(self._on_draw)

    def _get_pixbuf(self, bg: str) -> Optional[GdkPixbuf.Pixbuf]:
        if bg == self._cached_path:
            return self._cached_pb
        self._cached_path = bg
        self._cached_pb = None
        if bg and not bg.startswith("#") and Path(bg).is_file():
            try:
                self._cached_pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(bg, 960, 540, True)
            except Exception:
                self._cached_pb = None
        return self._cached_pb

    def _on_draw(self, _area, cr: cairo.Context, w: int, h: int) -> None:
        bg = (self._bg_getter() or "").strip()
        cr.save()
        rounded_rect(cr, 0, 0, w, h, 10)
        cr.clip()

        pb = self._get_pixbuf(bg)
        if pb is not None:
            pw, ph = pb.get_width(), pb.get_height()
            scale = max(w / float(pw), h / float(ph))
            dw, dh = pw * scale, ph * scale
            ox, oy = (w - dw) / 2.0, (h - dh) / 2.0
            cr.save()
            cr.translate(ox, oy)
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
            cr.paint()
            cr.restore()
        elif bg.startswith("#"):
            cr.set_source_rgb(*hex_to_rgb(bg))
            cr.rectangle(0, 0, w, h)
            cr.fill()
        else:
            cr.set_source_rgb(0.14, 0.16, 0.20)
            cr.rectangle(0, 0, w, h)
            cr.fill()

        # Subtle top greeter bar
        cr.set_source_rgba(0, 0, 0, 0.45)
        cr.rectangle(0, 0, w, 24)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(10.5)
        cr.move_to(w / 2.0 - 18, 16)
        cr.show_text("21:00")

        # Centered LightDM login card mockup
        cw, ch = 220, 114
        cx, cy = (w - cw) / 2.0, (h - ch) / 2.0 + 8
        rounded_rect(cr, cx, cy, cw, ch, 8)
        cr.set_source_rgba(0.12, 0.13, 0.16, 0.84)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.25)
        cr.set_line_width(1.0)
        cr.stroke()

        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.set_font_size(11.5)
        cr.move_to(cx + 16, cy + 26)
        cr.show_text("citrus")

        # Password field
        rounded_rect(cr, cx + 16, cy + 38, cw - 32, 24, 4)
        cr.set_source_rgba(1, 1, 1, 0.15)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.35)
        cr.stroke()
        cr.set_source_rgba(1, 1, 1, 0.75)
        cr.move_to(cx + 24, cy + 54)
        cr.show_text("••••••••")

        # Log In button
        rounded_rect(cr, cx + cw - 82, cy + 74, 66, 24, 4)
        cr.set_source_rgba(0.21, 0.52, 0.89, 0.95)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.98)
        cr.set_font_size(10.5)
        cr.move_to(cx + cw - 67, cy + 90)
        cr.show_text("Log In")

        cr.restore()
        rounded_rect(cr, 0.5, 0.5, w - 1, h - 1, 10)
        cr.set_source_rgba(0, 0, 0, 0.28)
        cr.set_line_width(1.0)
        cr.stroke()


# ---------------------------------------------------------------------------
# Cairo DrawingArea widgets
# ---------------------------------------------------------------------------

def make_palette_strip(colors: List[str], width: int = 132, height: int = 22) -> Gtk.DrawingArea:
    da = Gtk.DrawingArea()
    da.set_content_width(width)
    da.set_content_height(height)

    def on_draw(_area, cr: cairo.Context, w: int, h: int) -> None:
        if not colors:
            return
        rounded_rect(cr, 0.5, 0.5, w - 1, h - 1, 6)
        cr.save()
        cr.clip()
        sw = w / float(len(colors))
        for i, col in enumerate(colors):
            r, g, b = hex_to_rgb(col)
            cr.set_source_rgb(r, g, b)
            cr.rectangle(i * sw, 0, sw + 1, h)
            cr.fill()
        cr.restore()
        rounded_rect(cr, 0.5, 0.5, w - 1, h - 1, 6)
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.set_line_width(1.0)
        cr.stroke()

    da.set_draw_func(on_draw)
    return da


def make_labwc_mini_preview(info: LabwcThemeInfo, width: int = 180, height: int = 58) -> Gtk.DrawingArea:
    """Draw active + inactive mini titlebars using exact themerc colors."""
    da = Gtk.DrawingArea()
    da.set_content_width(width)
    da.set_content_height(height)

    def on_draw(_area, cr: cairo.Context, w: int, h: int) -> None:
        # Inactive bar (top-left, slightly behind)
        r_ib, g_ib, b_ib = hex_to_rgb(info.inactive_bg)
        r_if, g_if, b_if = hex_to_rgb(info.inactive_fg)
        r_ibr, g_ibr, b_ibr = hex_to_rgb(info.inactive_border)

        rounded_rect(cr, 1, 1, w - 18, 22, 5)
        cr.set_source_rgb(r_ib, g_ib, b_ib)
        cr.fill_preserve()
        cr.set_source_rgb(r_ibr, g_ibr, b_ibr)
        cr.set_line_width(1.2)
        cr.stroke()

        cr.set_source_rgb(r_if, g_if, b_if)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)
        cr.move_to(8, 15)
        cr.show_text("Inactive")

        # Active window (front)
        r_ab, g_ab, b_ab = hex_to_rgb(info.active_bg)
        r_af, g_af, b_af = hex_to_rgb(info.active_fg)
        r_abr, g_abr, b_abr = hex_to_rgb(info.active_border)
        r_mb, g_mb, b_mb = hex_to_rgb(info.menu_bg)
        r_bt, g_bt, b_bt = hex_to_rgb(info.button_color)

        ax, ay, aw, ah = 14, 18, w - 16, h - 20
        rounded_rect(cr, ax, ay, aw, ah, 6)
        cr.set_source_rgb(r_mb, g_mb, b_mb)
        cr.fill()

        # Titlebar clip
        cr.save()
        rounded_rect(cr, ax, ay, aw, ah, 6)
        cr.clip()
        cr.set_source_rgb(r_ab, g_ab, b_ab)
        cr.rectangle(ax, ay, aw, 22)
        cr.fill()
        cr.restore()

        # Border
        rounded_rect(cr, ax, ay, aw, ah, 6)
        cr.set_source_rgb(r_abr, g_abr, b_abr)
        cr.set_line_width(1.5)
        cr.stroke()

        # Active title text
        cr.set_source_rgb(r_af, g_af, b_af)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(10.5)
        cr.move_to(ax + 8, ay + 15)
        cr.show_text("Active Window")

        # 3 window control dots
        cr.set_source_rgb(r_bt, g_bt, b_bt)
        for idx in range(3):
            cx = ax + aw - 11 - idx * 12
            cy = ay + 11
            cr.arc(cx, cy, 3.2, 0, 6.283185)
            cr.fill()

    da.set_draw_func(on_draw)
    return da


class DesktopLivePreview(Gtk.DrawingArea):
    """Interactive live preview combining labwc frame + Qt palette + LXQt panel + UI font."""

    def __init__(self, state_getter, labwc_lookup, lxqt_lookup=None):
        super().__init__()
        self._state_getter = state_getter
        self._labwc_lookup = labwc_lookup
        self._lxqt_lookup = lxqt_lookup
        self.set_content_height(210)
        self.set_hexpand(True)
        self.set_draw_func(self._on_draw)

    def _on_draw(self, _area, cr: cairo.Context, w: int, h: int) -> None:
        st: AppearanceState = self._state_getter()
        pal = st.palette
        lab: Optional[LabwcThemeInfo] = self._labwc_lookup(st.labwc_theme)
        lxqt_info: Optional[LxqtThemeInfo] = self._lxqt_lookup(st.lxqt_theme) if self._lxqt_lookup else None

        # Subtle desktop backdrop
        pat = cairo.LinearGradient(0, 0, w, h)
        pat.add_color_stop_rgb(0.0, 0.16, 0.19, 0.24)
        pat.add_color_stop_rgb(1.0, 0.11, 0.13, 0.17)
        rounded_rect(cr, 0, 0, w, h, 10)
        cr.set_source(pat)
        cr.fill()

        panel_h = 26
        wx, wy = 24, 14
        ww, wh = max(240, w - 48), h - panel_h - 26
        rad = min(st.labwc_corner_radius, 16)

        # Drop shadow
        if st.labwc_drop_shadows:
            for s in (10, 6, 3):
                rounded_rect(cr, wx - s * 0.3, wy + s * 0.5, ww + s * 0.6, wh + s * 0.5, rad + 2)
                cr.set_source_rgba(0, 0, 0, 0.14)
                cr.fill()

        # Window body
        win_bg = hex_to_rgb(pal.get("window_color", "#efefef"))
        win_fg = hex_to_rgb(pal.get("window_text_color", "#000000"))
        base_bg = hex_to_rgb(pal.get("base_color", "#ffffff"))
        text_fg = hex_to_rgb(pal.get("text_color", "#000000"))
        hl_bg = hex_to_rgb(pal.get("highlight_color", "#308cc6"))
        hl_fg = hex_to_rgb(pal.get("highlighted_text_color", "#ffffff"))
        link_c = hex_to_rgb(pal.get("link_color", "#0000ff"))
        tip_bg = hex_to_rgb(pal.get("tooltip_base_color", "#ffffdc"))
        tip_fg = hex_to_rgb(pal.get("tooltip_text_color", "#000000"))

        act_bg = hex_to_rgb(lab.active_bg) if lab else hl_bg
        act_fg = hex_to_rgb(lab.active_fg) if lab else hl_fg
        act_bd = hex_to_rgb(lab.active_border) if lab else hl_bg
        btn_c = hex_to_rgb(lab.button_color) if lab else act_fg

        cr.save()
        rounded_rect(cr, wx, wy, ww, wh, rad)
        cr.clip()

        cr.set_source_rgb(*win_bg)
        cr.rectangle(wx, wy, ww, wh)
        cr.fill()

        # Titlebar
        tb_h = 30
        cr.set_source_rgb(*act_bg)
        cr.rectangle(wx, wy, ww, tb_h)
        cr.fill()

        # Titlebar text using labwc active font
        layout = PangoCairo.create_layout(cr)
        tf = st.labwc_font_active
        t_desc = Pango.FontDescription.from_string(
            f"{tf.name} {'Bold' if tf.weight == 'bold' else ''} {'Italic' if tf.slant == 'italic' else ''} {min(tf.size, 13)}"
        )
        layout.set_font_description(t_desc)
        layout.set_text(f"{st.lxqt_theme}  —  {st.labwc_theme or 'labwc'}", -1)
        cr.set_source_rgb(*act_fg)
        cr.move_to(wx + 12, wy + 6)
        PangoCairo.show_layout(cr, layout)

        # Window buttons
        cr.set_source_rgb(*btn_c)
        for i in range(3):
            cr.arc(wx + ww - 14 - i * 16, wy + tb_h / 2.0, 4.2, 0, 6.283185)
            cr.fill()

        # Content area using Qt UI font
        fam, fsz, fwt, fsl = qt_font_to_display(st.qt_font)
        ui_desc = Pango.FontDescription.from_string(
            f"{fam} {'Bold' if fwt == 'bold' else ''} {'Italic' if fsl == 'italic' else ''} {min(fsz, 12)}"
        )
        layout.set_font_description(ui_desc)

        # Left mock list view
        lx, ly = wx + 12, wy + tb_h + 12
        lw, lh = int(ww * 0.48), wh - tb_h - 24
        rounded_rect(cr, lx, ly, lw, lh, 4)
        cr.set_source_rgb(*base_bg)
        cr.fill_preserve()
        cr.set_source_rgba(*win_fg, 0.2)
        cr.set_line_width(1)
        cr.stroke()

        # Selected item
        rounded_rect(cr, lx + 4, ly + 5, lw - 8, 24, 3)
        cr.set_source_rgb(*hl_bg)
        cr.fill()
        layout.set_text("Selected Item", -1)
        cr.set_source_rgb(*hl_fg)
        cr.move_to(lx + 10, ly + 8)
        PangoCairo.show_layout(cr, layout)

        # Regular item
        layout.set_text("Normal List Entry", -1)
        cr.set_source_rgb(*text_fg)
        cr.move_to(lx + 10, ly + 35)
        PangoCairo.show_layout(cr, layout)

        # Link item
        layout.set_text("Clickable Link", -1)
        cr.set_source_rgb(*link_c)
        cr.move_to(lx + 10, ly + 60)
        PangoCairo.show_layout(cr, layout)

        # Right side controls
        rx = lx + lw + 14
        rw = max(80, ww - lw - 38)
        layout.set_text(f"UI Font: {fam} {fsz}pt", -1)
        cr.set_source_rgb(*win_fg)
        cr.move_to(rx, ly + 4)
        PangoCairo.show_layout(cr, layout)

        # Primary button
        rounded_rect(cr, rx, ly + 30, min(110, rw), 26, 4)
        cr.set_source_rgb(*hl_bg)
        cr.fill()
        layout.set_text("Apply", -1)
        cr.set_source_rgb(*hl_fg)
        cr.move_to(rx + 14, ly + 34)
        PangoCairo.show_layout(cr, layout)

        # Tooltip box
        rounded_rect(cr, rx, ly + 66, min(170, rw), 24, 4)
        cr.set_source_rgb(*tip_bg)
        cr.fill_preserve()
        cr.set_source_rgba(*tip_fg, 0.35)
        cr.set_line_width(1)
        cr.stroke()
        layout.set_text("Tooltip preview", -1)
        cr.set_source_rgb(*tip_fg)
        cr.move_to(rx + 8, ly + 69)
        PangoCairo.show_layout(cr, layout)

        cr.restore()

        # Outer window border
        rounded_rect(cr, wx + 0.5, wy + 0.5, ww - 1, wh - 1, rad)
        cr.set_source_rgb(*act_bd)
        cr.set_line_width(1.6)
        cr.stroke()

        # Bottom mini LXQt panel bar
        py = h - panel_h
        p_bg = hex_to_rgb(lxqt_info.panel_bg) if lxqt_info else win_bg
        p_fg = hex_to_rgb(lxqt_info.panel_fg) if lxqt_info else win_fg
        p_ac = hex_to_rgb(lxqt_info.panel_accent) if lxqt_info else hl_bg

        cr.save()
        rounded_rect(cr, 0, 0, w, h, 10)
        cr.clip()
        cr.set_source_rgb(*p_bg)
        cr.rectangle(0, py, w, panel_h)
        cr.fill()
        cr.set_source_rgba(*p_fg, 0.18)
        cr.rectangle(0, py, w, 1)
        cr.fill()

        p_desc = Pango.FontDescription.from_string(f"{fam} {min(fsz, 10)}")
        layout.set_font_description(p_desc)

        # Menu pill
        rounded_rect(cr, 8, py + 4, 54, panel_h - 8, 4)
        cr.set_source_rgba(*p_fg, 0.14)
        cr.fill()
        layout.set_text("Menu", -1)
        cr.set_source_rgb(*p_fg)
        cr.move_to(17, py + 5)
        PangoCairo.show_layout(cr, layout)

        # Active taskbar item
        rounded_rect(cr, 70, py + 4, 128, panel_h - 8, 4)
        cr.set_source_rgb(*p_ac)
        cr.fill()
        layout.set_text(f"{st.lxqt_theme}", -1)
        cr.set_source_rgb(*hl_fg)
        cr.move_to(78, py + 5)
        PangoCairo.show_layout(cr, layout)

        # Clock on right
        layout.set_text("18:20", -1)
        cr.set_source_rgb(*p_fg)
        cr.move_to(w - 48, py + 5)
        PangoCairo.show_layout(cr, layout)
        cr.restore()
