"""Read, write, and live-apply LXQt, labwc, GTK, icon, cursor, and font settings."""

from __future__ import annotations

import configparser
import copy
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional


HOME = Path.home()
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
LXQT_CONF = XDG_CONFIG / "lxqt" / "lxqt.conf"
SESSION_CONF = XDG_CONFIG / "lxqt" / "session.conf"
APPEARANCE_CONF = XDG_CONFIG / "lxqt" / "lxqt-config-appearance.conf"
GTK3_CONF = XDG_CONFIG / "gtk-3.0" / "settings.ini"
GTK2_CONF = HOME / ".gtkrc-2.0"
LABWC_RC = XDG_CONFIG / "labwc" / "rc.xml"
LABWC_ENV = XDG_CONFIG / "labwc" / "environment"
LIGHTDM_GREETER_CONF = Path("/etc/lightdm/lightdm-gtk-greeter.conf")
SYSTEM_BG_DIR = Path("/usr/share/backgrounds")
DEFAULT_ICON_INDEX = HOME / ".icons" / "default" / "index.theme"
PRESETS_FILE = XDG_CONFIG / "lxqt-appearance" / "presets.json"

PALETTE_KEYS = [
    ("window_color", "Window Background"),
    ("window_text_color", "Window Text"),
    ("base_color", "View / Input Background"),
    ("text_color", "View / Input Text"),
    ("highlight_color", "Highlight / Accent"),
    ("highlighted_text_color", "Highlighted Text"),
    ("link_color", "Link"),
    ("link_visited_color", "Visited Link"),
    ("tooltip_base_color", "Tooltip Background"),
    ("tooltip_text_color", "Tooltip Text"),
]

DEFAULT_PALETTE = {
    "window_color": "#efefef",
    "window_text_color": "#000000",
    "base_color": "#ffffff",
    "text_color": "#000000",
    "highlight_color": "#308cc6",
    "highlighted_text_color": "#ffffff",
    "link_color": "#0000ff",
    "link_visited_color": "#ff00ff",
    "tooltip_base_color": "#ffffdc",
    "tooltip_text_color": "#000000",
}

TOOLBAR_STYLES = [
    ("ToolButtonIconOnly", "Icons only", "GTK_TOOLBAR_ICONS"),
    ("ToolButtonTextOnly", "Text only", "GTK_TOOLBAR_TEXT"),
    ("ToolButtonTextBesideIcon", "Text beside icons", "GTK_TOOLBAR_BOTH_HORIZ"),
    ("ToolButtonTextUnderIcon", "Text under icons", "GTK_TOOLBAR_BOTH"),
    ("ToolButtonFollowStyle", "Follow style", "GTK_TOOLBAR_BOTH_HORIZ"),
]


@dataclass
class LabwcFont:
    name: str = "sans"
    size: int = 12
    slant: str = "normal"
    weight: str = "normal"


@dataclass
class AppearanceState:
    # LXQt / Qt
    lxqt_theme: str = "system"
    icon_theme: str = "Adwaita"
    qt_style: str = "Fusion"
    qt_font: str = "Sans,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
    tool_button_style: str = "ToolButtonTextBesideIcon"
    tool_bar_icon_size: int = 24
    palette: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PALETTE))

    # labwc window decorations
    labwc_theme: str = ""
    labwc_corner_radius: int = 8
    labwc_drop_shadows: bool = True
    labwc_font_active: LabwcFont = field(default_factory=lambda: LabwcFont("sans", 13, "normal", "bold"))
    labwc_font_inactive: LabwcFont = field(default_factory=lambda: LabwcFont("sans", 13, "normal", "bold"))
    labwc_font_menu: LabwcFont = field(default_factory=lambda: LabwcFont("sans", 12, "normal", "normal"))
    labwc_font_osd: LabwcFont = field(default_factory=lambda: LabwcFont("sans", 13, "normal", "normal"))

    # GTK
    control_gtk: bool = True
    gtk3_theme: str = "Adwaita"
    gtk2_theme: str = "Adwaita"

    # Cursor
    cursor_theme: str = "Adwaita"
    cursor_size: int = 24

    # Login screen (LightDM GTK Greeter)
    login_background: str = ""

    def clone(self) -> "AppearanceState":
        return copy.deepcopy(self)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AppearanceState":
        d = dict(data)
        for fk in ("labwc_font_active", "labwc_font_inactive", "labwc_font_menu", "labwc_font_osd"):
            if fk in d and isinstance(d[fk], dict):
                d[fk] = LabwcFont(**d[fk])
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in d.items() if k in valid})


# ---------------------------------------------------------------------------
# Helpers for Qt font <-> human/GTK font string
# ---------------------------------------------------------------------------

def qt_font_to_display(qt_font: str) -> tuple[str, int, str, str]:
    """Return (family, size_pt, weight_name, slant_name) from a QFont string."""
    s = qt_font.strip().strip('"')
    parts = s.split(",")
    family = parts[0].strip() if parts else "Sans"
    try:
        size = int(float(parts[1])) if len(parts) > 1 and parts[1] else 10
    except ValueError:
        size = 10
    weight = "normal"
    if len(parts) > 4:
        try:
            w = int(parts[4])
            # Qt6 uses CSS weights (400=normal, 700=bold); Qt5 used 50/75
            if w >= 600 or (60 <= w <= 99):
                weight = "bold"
        except ValueError:
            pass
    slant = "italic" if (len(parts) > 5 and parts[5].strip() in ("1", "2")) else "normal"
    return family, max(6, size), weight, slant


def display_to_qt_font(family: str, size: int, weight: str = "normal", slant: str = "normal") -> str:
    w = 700 if weight == "bold" else 400
    it = 1 if slant == "italic" else 0
    return f'"{family},{size},-1,5,{w},{it},0,0,0,0,0,0,0,0,0,1"'


def display_to_gtk_font(family: str, size: int, weight: str = "normal", slant: str = "normal") -> str:
    bits = [family]
    if weight == "bold":
        bits.append("Bold")
    if slant == "italic":
        bits.append("Italic")
    bits.append(str(size))
    return " ".join(bits)


# ---------------------------------------------------------------------------
# INI reader/writer that preserves Qt formatting (no space around '=', case-sensitive)
# ---------------------------------------------------------------------------

def _read_ini_sections(path: Path) -> Dict[str, Dict[str, str]]:
    sections: Dict[str, Dict[str, str]] = {}
    if not path.is_file():
        return sections
    cur = "General"
    sections[cur] = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1].strip()
            sections.setdefault(cur, {})
        elif "=" in line:
            k, v = line.split("=", 1)
            sections.setdefault(cur, {})[k.strip()] = v.strip()
    return sections


def _write_qt_ini(path: Path, updates: Dict[str, Dict[str, str]]) -> None:
    """Update keys in a Qt-style INI file while preserving unrelated keys/sections."""
    existing = _read_ini_sections(path)
    for sec, kv in updates.items():
        existing.setdefault(sec, {}).update(kv)

    lines: List[str] = []
    for sec, kv in existing.items():
        if not kv:
            continue
        lines.append(f"[{sec}]")
        for k in sorted(kv.keys()):
            lines.append(f"{k}={kv[k]}")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# labwc rc.xml reader/writer (preserves comments and formatting)
# ---------------------------------------------------------------------------

def _read_labwc_theme(rc_path: Path, state: AppearanceState) -> None:
    if not rc_path.is_file():
        return
    text = rc_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"<theme>(.*?)</theme>", text, re.DOTALL)
    if not m:
        return
    block = m.group(1)

    def tag_val(tag: str, src: str) -> Optional[str]:
        tm = re.search(rf"<{tag}>(.*?)</{tag}>", src, re.DOTALL)
        return tm.group(1).strip() if tm else None

    name = tag_val("name", block)
    if name is not None:
        state.labwc_theme = name
    cr = tag_val("cornerRadius", block)
    if cr and cr.isdigit():
        state.labwc_corner_radius = int(cr)
    ds = tag_val("dropShadows", block)
    if ds is not None:
        state.labwc_drop_shadows = ds.lower() in ("yes", "true", "1")

    place_map = {
        "ActiveWindow": "labwc_font_active",
        "InActiveWindow": "labwc_font_inactive",
        "MenuItem": "labwc_font_menu",
        "OnScreenDisplay": "labwc_font_osd",
    }
    for fm in re.finditer(r'<font\s+place="([^"]+)"\s*>(.*?)</font>', block, re.DOTALL):
        place, fbody = fm.group(1), fm.group(2)
        attr = place_map.get(place)
        if not attr:
            continue
        fn = tag_val("name", fbody) or "sans"
        fs = tag_val("size", fbody)
        fsl = tag_val("slant", fbody) or "normal"
        fw = tag_val("weight", fbody) or "normal"
        setattr(
            state,
            attr,
            LabwcFont(
                name=fn,
                size=int(fs) if fs and fs.isdigit() else 12,
                slant=fsl,
                weight=fw,
            ),
        )


def _write_labwc_theme(rc_path: Path, state: AppearanceState) -> bool:
    if not rc_path.is_file():
        return False
    text = rc_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"(<theme>)(.*?)(</theme>)", text, re.DOTALL)
    if not m:
        return False
    block = m.group(2)

    def replace_or_insert(src: str, tag: str, value: str) -> str:
        pat = rf"(<{tag}>)(.*?)(</{tag}>)"
        if re.search(pat, src, re.DOTALL):
            return re.sub(pat, rf"\g<1>{value}\g<3>", src, count=1, flags=re.DOTALL)
        return f"\n    <{tag}>{value}</{tag}>" + src

    if state.labwc_theme:
        block = replace_or_insert(block, "name", state.labwc_theme)
    block = replace_or_insert(block, "cornerRadius", str(state.labwc_corner_radius))
    block = replace_or_insert(block, "dropShadows", "yes" if state.labwc_drop_shadows else "no")

    place_map = [
        ("ActiveWindow", state.labwc_font_active),
        ("InActiveWindow", state.labwc_font_inactive),
        ("MenuItem", state.labwc_font_menu),
        ("OnScreenDisplay", state.labwc_font_osd),
    ]
    for place, font in place_map:
        fpat = rf'(<font\s+place="{place}"\s*>)(.*?)(</font>)'
        fm = re.search(fpat, block, re.DOTALL)
        if fm:
            fbody = fm.group(2)
            fbody = replace_or_insert(fbody, "name", font.name)
            fbody = replace_or_insert(fbody, "size", str(font.size))
            fbody = replace_or_insert(fbody, "slant", font.slant)
            fbody = replace_or_insert(fbody, "weight", font.weight)
            block = block[: fm.start(2)] + fbody + block[fm.end(2) :]

    new_text = text[: m.start(2)] + block + text[m.end(2) :]
    if new_text != text:
        rc_path.write_text(new_text, encoding="utf-8")
        return True
    return False


def _write_labwc_env(env_path: Path, updates: Dict[str, str]) -> bool:
    """Update KEY=VALUE lines in ~/.config/labwc/environment while preserving comments."""
    lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines() if env_path.is_file() else []
    remaining = dict(updates)
    new_lines: List[str] = []
    for line in lines:
        stripped = line.strip()
        replaced = False
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                new_lines.append(f"{k}={remaining.pop(k)}")
                replaced = True
        if not replaced:
            new_lines.append(line)
    for k, v in remaining.items():
        new_lines.append(f"{k}={v}")
    new_text = "\n".join(new_lines).rstrip() + "\n"
    old_text = env_path.read_text(encoding="utf-8", errors="replace") if env_path.is_file() else ""
    if new_text != old_text:
        env_path.parent.mkdir(parents=True, exist_ok=True)
        env_path.write_text(new_text, encoding="utf-8")
        return True
    return False


def _read_lightdm_background() -> str:
    if not LIGHTDM_GREETER_CONF.is_file():
        return ""
    secs = _read_ini_sections(LIGHTDM_GREETER_CONF)
    return secs.get("greeter", {}).get("background", "").strip()


def _apply_lightdm_background(bg_value: str) -> tuple[bool, str, str]:
    """Update LightDM GTK Greeter background via pkexec.

    Returns (ok, effective_bg_value, message).
    """
    bg_value = bg_value.strip()
    if not bg_value:
        return True, "", ""

    target_bg = bg_value
    copy_src = ""
    if not bg_value.startswith("#"):
        src_path = Path(bg_value)
        if not src_path.is_file():
            return False, bg_value, f"Login image not found: {bg_value}"
        # LightDM runs as user 'lightdm' and cannot read inside 0700 home directories.
        world_dirs = ("/usr/share/backgrounds/", "/usr/share/lxqt/wallpapers/")
        if not any(str(src_path).startswith(d) for d in world_dirs):
            ext = src_path.suffix.lower() or ".png"
            target_bg = str(SYSTEM_BG_DIR / f"lxqt-appearance-greeter{ext}")
            copy_src = str(src_path)

    helper = (
        "import os, pathlib, shutil, sys\n"
        "conf_p, bg_val, copy_src = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]\n"
        "if copy_src:\n"
        "    dst = pathlib.Path(bg_val)\n"
        "    dst.parent.mkdir(parents=True, exist_ok=True)\n"
        "    shutil.copy2(copy_src, dst)\n"
        "    os.chmod(dst, 0o644)\n"
        "lines = conf_p.read_text(encoding='utf-8', errors='replace').splitlines() if conf_p.is_file() else ['[greeter]']\n"
        "out, in_g, saw_bg, saw_ubg = [], False, False, False\n"
        "for line in lines:\n"
        "    s = line.strip()\n"
        "    if s.startswith('[') and s.endswith(']'):\n"
        "        if in_g:\n"
        "            if not saw_bg: out.append(f'background={bg_val}'); saw_bg = True\n"
        "            if not saw_ubg: out.append('user-background=false'); saw_ubg = True\n"
        "        in_g = (s.lower() == '[greeter]')\n"
        "        out.append(line)\n"
        "    elif in_g and s.startswith('background='):\n"
        "        out.append(f'background={bg_val}'); saw_bg = True\n"
        "    elif in_g and s.startswith('user-background='):\n"
        "        out.append('user-background=false'); saw_ubg = True\n"
        "    else:\n"
        "        out.append(line)\n"
        "if not any(l.strip().lower() == '[greeter]' for l in out):\n"
        "    out.append('[greeter]')\n"
        "if not saw_bg: out.append(f'background={bg_val}')\n"
        "if not saw_ubg: out.append('user-background=false')\n"
        "conf_p.write_text('\\n'.join(out).rstrip() + '\\n', encoding='utf-8')\n"
    )
    try:
        res = subprocess.run(
            ["pkexec", "python3", "-c", helper, str(LIGHTDM_GREETER_CONF), target_bg, copy_src],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res.returncode == 0:
            return True, target_bg, "Updated LightDM login image"
        err = (res.stderr or "").strip().splitlines()[-1] if res.stderr else "authentication cancelled"
        return False, bg_value, f"Login image skipped ({err})"
    except Exception as exc:
        return False, bg_value, f"Login image failed ({exc})"


# ---------------------------------------------------------------------------
# Load & Apply full state
# ---------------------------------------------------------------------------

def load_state() -> AppearanceState:
    state = AppearanceState()

    # 1. lxqt.conf
    lxqt = _read_ini_sections(LXQT_CONF)
    gen = lxqt.get("General", {})
    if "theme" in gen:
        state.lxqt_theme = gen["theme"]
    if "icon_theme" in gen:
        state.icon_theme = gen["icon_theme"]
    if "tool_button_style" in gen:
        state.tool_button_style = gen["tool_button_style"]
    if "tool_bar_icon_size" in gen and gen["tool_bar_icon_size"].isdigit():
        state.tool_bar_icon_size = int(gen["tool_bar_icon_size"])

    qt = lxqt.get("Qt", {})
    if "style" in qt:
        state.qt_style = qt["style"]
    if "font" in qt:
        state.qt_font = qt["font"]

    pal = lxqt.get("Palette", {})
    for k, _ in PALETTE_KEYS:
        if k in pal and pal[k].startswith("#"):
            state.palette[k] = pal[k]

    # 2. lxqt-config-appearance.conf
    appc = _read_ini_sections(APPEARANCE_CONF)
    ctrl = appc.get("General", {}).get("ControlGTKThemeEnabled", "true")
    state.control_gtk = ctrl.lower() == "true"

    # 3. session.conf (cursor)
    sess = _read_ini_sections(SESSION_CONF)
    mouse = sess.get("Mouse", {})
    if "cursor_theme" in mouse:
        state.cursor_theme = mouse["cursor_theme"]
    if "cursor_size" in mouse and mouse["cursor_size"].isdigit():
        state.cursor_size = int(mouse["cursor_size"])

    # 4. GTK 3
    gtk3 = _read_ini_sections(GTK3_CONF).get("Settings", {})
    if "gtk-theme-name" in gtk3:
        state.gtk3_theme = gtk3["gtk-theme-name"]
    if not mouse.get("cursor_theme") and "gtk-cursor-theme-name" in gtk3:
        state.cursor_theme = gtk3["gtk-cursor-theme-name"]

    # 5. GTK 2
    if GTK2_CONF.is_file():
        t2 = GTK2_CONF.read_text(encoding="utf-8", errors="replace")
        m2 = re.search(r'^\s*gtk-theme-name\s*=\s*"([^"]+)"', t2, re.MULTILINE)
        if m2:
            state.gtk2_theme = m2.group(1)

    # 6. labwc rc.xml
    _read_labwc_theme(LABWC_RC, state)

    # 7. LightDM login background
    state.login_background = _read_lightdm_background()

    return state


def apply_state(state: AppearanceState) -> List[str]:
    """Write all config files and trigger live reloads. Returns list of status notes."""
    notes: List[str] = []

    # 1. lxqt.conf (bump __theme_updated__ so LXQt reloads live!)
    now_ms = str(int(time.time() * 1000))
    lxqt_updates = {
        "General": {
            "__userfile__": "true",
            "__theme_updated__": now_ms,
            "theme": state.lxqt_theme,
            "icon_theme": state.icon_theme,
            "tool_button_style": state.tool_button_style,
            "tool_bar_icon_size": str(state.tool_bar_icon_size),
        },
        "Qt": {
            "style": state.qt_style,
            "font": state.qt_font,
        },
        "Palette": {k: state.palette.get(k, DEFAULT_PALETTE[k]) for k, _ in PALETTE_KEYS},
    }
    _write_qt_ini(LXQT_CONF, lxqt_updates)
    notes.append("Updated LXQt theme, palette, style & font")

    # 2. session.conf (cursor)
    _write_qt_ini(
        SESSION_CONF,
        {
            "Mouse": {
                "cursor_theme": state.cursor_theme,
                "cursor_size": str(state.cursor_size),
            }
        },
    )

    # 3. ~/.icons/default/index.theme (fallback cursor theme for XWayland/apps)
    DEFAULT_ICON_INDEX.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_ICON_INDEX.write_text(
        f"[Icon Theme]\nName=Default\nComment=Default Cursor Theme\nInherits={state.cursor_theme}\n",
        encoding="utf-8",
    )

    # 4. GTK 3 & GTK 2
    if state.control_gtk:
        fam, sz, wt, sl = qt_font_to_display(state.qt_font)
        gtk_font = display_to_gtk_font(fam, sz, wt, sl)
        gtk_tb = "GTK_TOOLBAR_BOTH_HORIZ"
        for qt_k, _, g_k in TOOLBAR_STYLES:
            if qt_k == state.tool_button_style:
                gtk_tb = g_k
                break

        GTK3_CONF.parent.mkdir(parents=True, exist_ok=True)
        GTK3_CONF.write_text(
            "# Managed by lxqt-appearance\n"
            "[Settings]\n"
            f"gtk-theme-name = {state.gtk3_theme}\n"
            f"gtk-icon-theme-name = {state.icon_theme}\n"
            f"gtk-font-name = {gtk_font}\n"
            "gtk-menu-images = 1\n"
            "gtk-button-images = 1\n"
            f"gtk-toolbar-style = {gtk_tb}\n"
            f"gtk-cursor-theme-name = {state.cursor_theme}\n"
            f"gtk-cursor-theme-size = {state.cursor_size}\n",
            encoding="utf-8",
        )

        GTK2_CONF.write_text(
            "# Managed by lxqt-appearance\n"
            f'gtk-theme-name = "{state.gtk2_theme}"\n'
            f'gtk-icon-theme-name = "{state.icon_theme}"\n'
            f'gtk-font-name = "{gtk_font}"\n'
            "gtk-button-images = 1\n"
            "gtk-menu-images = 1\n"
            f"gtk-toolbar-style = {gtk_tb}\n"
            f'gtk-cursor-theme-name = "{state.cursor_theme}"\n'
            f"gtk-cursor-theme-size = {state.cursor_size}\n",
            encoding="utf-8",
        )

        # Live-notify GTK/Wayland apps via gsettings (best-effort)
        for key, val in [
            ("gtk-theme", state.gtk3_theme),
            ("icon-theme", state.icon_theme),
            ("cursor-theme", state.cursor_theme),
            ("cursor-size", str(state.cursor_size)),
            ("font-name", gtk_font),
        ]:
            try:
                subprocess.run(
                    ["gsettings", "set", "org.gnome.desktop.interface", key, val],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            except Exception:
                pass
        notes.append("Synced GTK 3, GTK 2 & gsettings")

    # 5. labwc environment (live cursor theme/size) + rc.xml + reconfigure
    env_changed = _write_labwc_env(
        LABWC_ENV,
        {
            "XCURSOR_THEME": state.cursor_theme,
            "XCURSOR_SIZE": str(state.cursor_size),
        },
    )
    rc_changed = _write_labwc_theme(LABWC_RC, state)

    # Update session/XWayland env so newly launched & X11 apps pick up the cursor too
    cursor_env = dict(os.environ)
    cursor_env["XCURSOR_THEME"] = state.cursor_theme
    cursor_env["XCURSOR_SIZE"] = str(state.cursor_size)
    try:
        subprocess.run(
            ["dbus-update-activation-environment", "XCURSOR_THEME", "XCURSOR_SIZE"],
            env=cursor_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ["xrdb", "-merge"],
            input=f"Xcursor.theme: {state.cursor_theme}\nXcursor.size: {state.cursor_size}\n",
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except Exception:
        pass

    if rc_changed or env_changed:
        try:
            subprocess.run(
                ["labwc", "--reconfigure"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            notes.append("Reconfigured labwc (frame & cursor)")
        except Exception:
            notes.append("Updated labwc config (reconfigure skipped)")

    # 6. LightDM login background (only prompt via pkexec when actually changed)
    current_bg = _read_lightdm_background()
    if state.login_background and state.login_background != current_bg:
        ok, effective_bg, msg = _apply_lightdm_background(state.login_background)
        if ok:
            state.login_background = effective_bg
        if msg:
            notes.append(msg)

    return notes


# ---------------------------------------------------------------------------
# User custom presets
# ---------------------------------------------------------------------------

def load_user_presets() -> Dict[str, dict]:
    if not PRESETS_FILE.is_file():
        return {}
    try:
        return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_user_preset(name: str, state: AppearanceState) -> None:
    presets = load_user_presets()
    presets[name] = state.to_dict()
    PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PRESETS_FILE.write_text(json.dumps(presets, indent=2), encoding="utf-8")


def delete_user_preset(name: str) -> None:
    presets = load_user_presets()
    if name in presets:
        del presets[name]
        PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
        PRESETS_FILE.write_text(json.dumps(presets, indent=2), encoding="utf-8")
