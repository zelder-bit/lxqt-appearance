"""Discover installed LXQt themes, palettes, labwc themes, GTK themes, icons, cursors, and packs."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .config import DEFAULT_PALETTE, PALETTE_KEYS, _read_ini_sections


HOME = Path.home()
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share"))

LXQT_THEME_DIRS = [XDG_DATA_HOME / "lxqt" / "themes", Path("/usr/share/lxqt/themes")]
PALETTE_DIRS = [XDG_DATA_HOME / "lxqt" / "palettes", Path("/usr/share/lxqt/palettes")]
THEME_DIRS = [HOME / ".themes", XDG_DATA_HOME / "themes", Path("/usr/share/themes")]
ICON_DIRS = [XDG_DATA_HOME / "icons", HOME / ".icons", Path("/usr/share/icons")]


@dataclass
class PaletteInfo:
    name: str
    path: Path
    colors: Dict[str, str]
    is_user: bool = False


@dataclass
class LabwcThemeInfo:
    name: str
    path: Path
    themerc: Path
    active_bg: str = "#3584e4"
    active_fg: str = "#ffffff"
    active_border: str = "#2663ae"
    inactive_bg: str = "#555555"
    inactive_fg: str = "#dddddd"
    inactive_border: str = "#444444"
    button_color: str = "#ffffff"
    menu_bg: str = "#f0f0f0"
    menu_fg: str = "#000000"
    is_user: bool = False


@dataclass
class LxqtThemeInfo:
    name: str
    path: Path
    is_user: bool = False
    preview_colors: List[str] = field(default_factory=list)
    panel_bg: str = "#2b2b2b"
    panel_fg: str = "#eeeeee"
    panel_accent: str = "#3584e4"


@dataclass
class IconThemeInfo:
    name: str
    display_name: str
    path: Path
    comment: str = ""
    inherits: List[str] = field(default_factory=list)
    is_user: bool = False


@dataclass
class CursorThemeInfo:
    name: str
    display_name: str
    path: Path
    cursors_dir: Path
    is_user: bool = False


@dataclass
class ThemePack:
    """A coordinated theme pack matching LXQt + Palette + labwc + GTK + Icons."""
    name: str
    lxqt_theme: Optional[str] = None
    palette_name: Optional[str] = None
    palette_colors: Optional[Dict[str, str]] = None
    labwc_theme: Optional[str] = None
    labwc_info: Optional[LabwcThemeInfo] = None
    gtk3_theme: Optional[str] = None
    gtk2_theme: Optional[str] = None
    icon_theme: Optional[str] = None


def _normalize_color(val: str) -> Optional[str]:
    val = val.strip().split()[0] if val.strip() else ""
    if re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", val):
        return val[:7].lower()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", val):
        r, g, b = val[1], val[2], val[3]
        return f"#{r}{r}{g}{g}{b}{b}".lower()
    return None


def _parse_themerc(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("!") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            out[k.strip().lower()] = v.strip()
    except OSError:
        pass
    return out


def discover_palettes() -> List[PaletteInfo]:
    seen: Dict[str, PaletteInfo] = {}
    for d in PALETTE_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.name in seen:
                continue
            secs = _read_ini_sections(p)
            pal = secs.get("Palette", {})
            if not pal:
                continue
            colors = dict(DEFAULT_PALETTE)
            for k, _ in PALETTE_KEYS:
                if k in pal:
                    c = _normalize_color(pal[k])
                    if c:
                        colors[k] = c
            seen[p.name] = PaletteInfo(name=p.name, path=p, colors=colors, is_user=is_user)
    return sorted(seen.values(), key=lambda x: (not x.is_user, x.name.lower()))


def _extract_qss_color(block: str, prop_pat: str) -> Optional[str]:
    m = re.search(rf"(?:{prop_pat})\s*:\s*([^;}}]+)", block, re.IGNORECASE)
    if not m:
        return None
    val = m.group(1)
    hm = re.search(r"#[0-9a-fA-F]{6}\b", val)
    if hm:
        return hm.group(0).lower()
    rm = re.search(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", val)
    if rm:
        r, g, b = (max(0, min(255, int(rm.group(i)))) for i in (1, 2, 3))
        return f"#{r:02x}{g:02x}{b:02x}"
    return None


def _parse_lxqt_panel_colors(qss_path: Path, pal_colors: Optional[Dict[str, str]]) -> tuple[str, str, str]:
    bg = pal_colors["window_color"] if pal_colors else "#2b2b2b"
    fg = pal_colors["window_text_color"] if pal_colors else "#eeeeee"
    accent = pal_colors["highlight_color"] if pal_colors else "#3584e4"
    if not qss_path.is_file():
        return bg, fg, accent
    txt = qss_path.read_text(encoding="utf-8", errors="replace")
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.DOTALL)
    m_bg = re.search(r"#BackgroundWidget\s*\{([^}]*)\}", txt)
    if m_bg:
        c = _extract_qss_color(m_bg.group(1), r"background-color|background")
        if c:
            bg = c
    m_fg = re.search(r"Plugin\s*>\s*QWidget[^{]*\{([^}]*)\}", txt)
    if m_fg:
        c = _extract_qss_color(m_fg.group(1), r"(?<!-)color")
        if c:
            fg = c
    m_ac = re.search(r"#TaskBar\s+QToolButton:on[^{]*\{([^}]*)\}", txt)
    if m_ac:
        c = _extract_qss_color(m_ac.group(1), r"background-color|background")
        if c:
            accent = c
    return bg, fg, accent


def discover_lxqt_themes(palettes: Optional[List[PaletteInfo]] = None) -> List[LxqtThemeInfo]:
    pal_map = {p.name.lower(): p.colors for p in (palettes or [])}
    seen: Dict[str, LxqtThemeInfo] = {}
    for d in LXQT_THEME_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_dir() or p.name.startswith("."):
                continue
            if p.name in seen:
                continue
            pal_c = pal_map.get(p.name.lower())
            qss = p / "lxqt-panel.qss"
            panel_bg, panel_fg, panel_accent = _parse_lxqt_panel_colors(qss, pal_c)
            # Extract preview colors from matching palette or qss
            colors: List[str] = []
            if pal_c:
                colors = [
                    pal_c["window_color"],
                    pal_c["base_color"],
                    pal_c["highlight_color"],
                    pal_c["window_text_color"],
                ]
            else:
                if qss.is_file():
                    txt = qss.read_text(encoding="utf-8", errors="replace")
                    found = []
                    for m in re.finditer(r"#[0-9a-fA-F]{6}\b", txt):
                        c = m.group(0).lower()
                        if c not in found:
                            found.append(c)
                        if len(found) >= 4:
                            break
                    colors = found
            seen[p.name] = LxqtThemeInfo(
                name=p.name,
                path=p,
                is_user=is_user,
                preview_colors=colors,
                panel_bg=panel_bg,
                panel_fg=panel_fg,
                panel_accent=panel_accent,
            )
    return sorted(seen.values(), key=lambda x: (not x.is_user, x.name.lower()))


def discover_labwc_themes() -> List[LabwcThemeInfo]:
    seen: Dict[str, LabwcThemeInfo] = {}
    for d in THEME_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_dir() or p.name.startswith("."):
                continue
            if p.name in seen:
                continue
            rc = None
            for sub in ("labwc/themerc", "openbox-3/themerc"):
                cand = p / sub
                if cand.is_file():
                    rc = cand
                    break
            if rc is None:
                continue
            kv = _parse_themerc(rc)

            def pick(*keys: str, default: str) -> str:
                for k in keys:
                    if k in kv:
                        c = _normalize_color(kv[k])
                        if c:
                            return c
                return default

            info = LabwcThemeInfo(
                name=p.name,
                path=p,
                themerc=rc,
                active_bg=pick("window.active.title.bg.color", "window.active.label.bg.color", default="#3584e4"),
                active_fg=pick("window.active.label.text.color", default="#ffffff"),
                active_border=pick("window.active.border.color", "border.color", default="#2663ae"),
                inactive_bg=pick("window.inactive.title.bg.color", "window.inactive.label.bg.color", default="#555555"),
                inactive_fg=pick("window.inactive.label.text.color", default="#dddddd"),
                inactive_border=pick("window.inactive.border.color", "border.color", default="#444444"),
                button_color=pick(
                    "window.active.button.unpressed.image.color",
                    "window.active.label.text.color",
                    default="#ffffff",
                ),
                menu_bg=pick("menu.items.bg.color", default="#f0f0f0"),
                menu_fg=pick("menu.items.text.color", default="#000000"),
                is_user=is_user,
            )
            seen[p.name] = info
    return sorted(seen.values(), key=lambda x: (not x.is_user, x.name.lower()))


def discover_gtk_themes(version: int = 3) -> List[str]:
    sub = "gtk-3.0" if version == 3 else "gtk-2.0"
    user_themes: List[str] = []
    sys_themes: List[str] = []
    seen = set()
    for d in THEME_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_dir() or p.name.startswith(".") or p.name in seen:
                continue
            if (p / sub).is_dir():
                seen.add(p.name)
                (user_themes if is_user else sys_themes).append(p.name)
    return sorted(user_themes, key=str.lower) + sorted(sys_themes, key=str.lower)


def discover_icon_themes() -> List[IconThemeInfo]:
    seen: Dict[str, IconThemeInfo] = {}
    for d in ICON_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_dir() or p.name in ("default", "hicolor") or p.name.startswith("."):
                continue
            if p.name in seen:
                continue
            idx = p / "index.theme"
            if not idx.is_file():
                continue
            secs = _read_ini_sections(idx)
            it = secs.get("Icon Theme", {})
            if not it.get("Directories"):
                # Cursor-only themes usually have no Directories key
                continue
            if it.get("Hidden", "").lower() == "true":
                continue
            inherits = [x.strip() for x in it.get("Inherits", "").split(",") if x.strip()]
            seen[p.name] = IconThemeInfo(
                name=p.name,
                display_name=it.get("Name", p.name),
                path=p,
                comment=it.get("Comment", ""),
                inherits=inherits,
                is_user=is_user,
            )
    return sorted(seen.values(), key=lambda x: (not x.is_user, x.display_name.lower()))


def discover_cursor_themes() -> List[CursorThemeInfo]:
    seen: Dict[str, CursorThemeInfo] = {}
    for d in ICON_DIRS:
        if not d.is_dir():
            continue
        is_user = str(d).startswith(str(HOME))
        for p in sorted(d.iterdir()):
            if not p.is_dir() or p.name == "default" or p.name.startswith("."):
                continue
            if p.name in seen:
                continue
            cdir = p / "cursors"
            if not cdir.is_dir():
                continue
            disp = p.name
            idx = p / "index.theme"
            if idx.is_file():
                secs = _read_ini_sections(idx)
                disp = secs.get("Icon Theme", {}).get("Name", p.name)
            seen[p.name] = CursorThemeInfo(
                name=p.name,
                display_name=disp,
                path=p,
                cursors_dir=cdir,
                is_user=is_user,
            )
    return sorted(seen.values(), key=lambda x: (not x.is_user, x.display_name.lower()))


def discover_qt_styles() -> List[str]:
    styles = ["Fusion", "Windows"]
    plugin_dirs = [
        Path("/usr/lib/x86_64-linux-gnu/qt6/plugins/styles"),
        Path("/usr/lib/qt6/plugins/styles"),
    ]
    for d in plugin_dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.so")):
            name = f.stem
            if name.startswith("lib"):
                name = name[3:]
            if name.endswith("style"):
                name = name[:-5]
            if name and name.lower() not in {s.lower() for s in styles}:
                styles.append(name)
    return styles


def discover_theme_packs(
    lxqt_themes: List[LxqtThemeInfo],
    palettes: List[PaletteInfo],
    labwc_themes: List[LabwcThemeInfo],
    gtk3_themes: List[str],
    gtk2_themes: List[str],
    icon_themes: List[IconThemeInfo],
) -> List[ThemePack]:
    """Auto-detect coordinated multi-component theme packs (like Clearwater, Mspaint, Glazed, etc.)."""
    pal_by_low = {p.name.lower(): p for p in palettes}
    lab_by_low = {t.name.lower(): t for t in labwc_themes}
    g3_by_low = {t.lower(): t for t in gtk3_themes}
    g2_by_low = {t.lower(): t for t in gtk2_themes}
    icon_by_low = {t.name.lower(): t.name for t in icon_themes}

    packs: List[ThemePack] = []
    for lt in lxqt_themes:
        low = lt.name.lower()
        base = low.split("-")[0]  # e.g. "Mspaint-Inverted" -> "mspaint", "Maple-Roast" -> "maple"
        pal = pal_by_low.get(low)
        lab = lab_by_low.get(low)
        g3 = g3_by_low.get(low)
        g2 = g2_by_low.get(low)
        ico = (
            icon_by_low.get(f"{low}-icons")
            or icon_by_low.get(f"{base}-icons")
            or icon_by_low.get(low)
        )
        # Include if it coordinates at least 2 components (e.g. LXQt + Palette/labwc/GTK)
        score = sum(x is not None for x in (pal, lab, g3, ico))
        if score >= 2 or (lt.is_user and score >= 1):
            packs.append(
                ThemePack(
                    name=lt.name,
                    lxqt_theme=lt.name,
                    palette_name=pal.name if pal else None,
                    palette_colors=pal.colors if pal else None,
                    labwc_theme=lab.name if lab else None,
                    labwc_info=lab,
                    gtk3_theme=g3,
                    gtk2_theme=g2,
                    icon_theme=ico,
                )
            )
    return packs


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".bmp"}


def discover_login_wallpapers() -> List[Path]:
    """Find candidate login screen background images across system and user wallpaper dirs."""
    search_dirs = [
        Path("/usr/share/backgrounds"),
        Path("/usr/share/lxqt/wallpapers"),
        HOME / "Pictures" / "backgrounds" / "curated",
        HOME / "Pictures" / "backgrounds",
    ]
    seen: set[str] = set()
    found: List[Path] = []
    for d in search_dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                rp = str(p.resolve())
                if rp not in seen:
                    seen.add(rp)
                    found.append(p)
            elif p.is_dir() and d == Path("/usr/share/backgrounds"):
                for sub in sorted(p.iterdir(), key=lambda x: x.name.lower()):
                    if sub.is_file() and sub.suffix.lower() in IMAGE_EXTS:
                        rp = str(sub.resolve())
                        if rp not in seen:
                            seen.add(rp)
                            found.append(sub)
    return found

