"""GTK 4 user interface for LXQt Appearance."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import __version__  # noqa: E402
from .config import (  # noqa: E402
    AppearanceState,
    DEFAULT_PALETTE,
    LabwcFont,
    PALETTE_KEYS,
    TOOLBAR_STYLES,
    apply_state,
    delete_user_preset,
    display_to_qt_font,
    load_state,
    load_user_presets,
    qt_font_to_display,
    save_user_preset,
)
from .discovery import (  # noqa: E402
    CursorThemeInfo,
    IconThemeInfo,
    LabwcThemeInfo,
    LxqtThemeInfo,
    PaletteInfo,
    ThemePack,
    discover_cursor_themes,
    discover_gtk_themes,
    discover_icon_themes,
    discover_labwc_themes,
    discover_login_wallpapers,
    discover_lxqt_themes,
    discover_palettes,
    discover_qt_styles,
    discover_theme_packs,
)
from .previews import (  # noqa: E402
    DesktopLivePreview,
    LoginScreenPreview,
    SAMPLE_CURSORS,
    find_sample_icons,
    load_icon_texture,
    load_wallpaper_thumbnail,
    load_xcursor_texture,
    make_labwc_mini_preview,
    make_palette_strip,
)


APP_CSS = """
.sidebar-nav {
    padding: 8px;
}
.sidebar-nav row {
    border-radius: 8px;
    padding: 8px 10px;
    margin: 2px 0;
}
.section-title {
    font-size: 18px;
    font-weight: 700;
}
.section-subtitle {
    opacity: 0.72;
    font-size: 12px;
}
.card {
    border: 1px solid alpha(currentColor, 0.14);
    border-radius: 10px;
    padding: 10px 12px;
    background-color: alpha(currentColor, 0.03);
}
.card:hover {
    background-color: alpha(currentColor, 0.06);
}
.card-selected {
    border: 2px solid @theme_selected_bg_color;
    background-color: alpha(@theme_selected_bg_color, 0.10);
}
.pill {
    font-size: 10.5px;
    padding: 2px 7px;
    border-radius: 999px;
    background-color: alpha(currentColor, 0.09);
    opacity: 0.85;
}
.pill-accent {
    font-size: 11px;
    font-weight: 600;
    padding: 3px 9px;
    border-radius: 999px;
    background-color: alpha(@theme_selected_bg_color, 0.18);
}
.action-bar {
    border-top: 1px solid alpha(currentColor, 0.14);
    padding: 10px 16px;
}
.group-box {
    border: 1px solid alpha(currentColor, 0.12);
    border-radius: 10px;
    padding: 12px 14px;
    background-color: alpha(currentColor, 0.02);
}
.group-heading {
    font-size: 13.5px;
    font-weight: 700;
    margin-bottom: 4px;
}
.mono-val {
    font-family: monospace;
    font-size: 11.5px;
    opacity: 0.8;
}
"""


def _rgba_from_hex(hex_str: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(hex_str):
        rgba.parse("#808080")
    return rgba


def _hex_from_rgba(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, int(round(rgba.red * 255))))
    g = max(0, min(255, int(round(rgba.green * 255))))
    b = max(0, min(255, int(round(rgba.blue * 255))))
    return f"#{r:02x}{g:02x}{b:02x}"


def _make_pill(text: str, accent: bool = False) -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.add_css_class("pill-accent" if accent else "pill")
    return lbl


class AppearanceWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application):
        super().__init__(application=app, title="LXQt Appearance")
        self.set_default_size(1040, 740)
        self.set_size_request(820, 560)

        # Load current system state + discovery
        self.saved_state: AppearanceState = load_state()
        self.state: AppearanceState = self.saved_state.clone()
        self._suppress_sync = False

        self.palettes: List[PaletteInfo] = discover_palettes()
        self.palettes_by_low: Dict[str, PaletteInfo] = {p.name.lower(): p for p in self.palettes}
        self.lxqt_themes: List[LxqtThemeInfo] = discover_lxqt_themes(self.palettes)
        self.lxqt_by_name: Dict[str, LxqtThemeInfo] = {t.name: t for t in self.lxqt_themes}
        self.labwc_themes: List[LabwcThemeInfo] = discover_labwc_themes()
        self.labwc_by_name: Dict[str, LabwcThemeInfo] = {t.name: t for t in self.labwc_themes}
        self.gtk3_themes: List[str] = discover_gtk_themes(3)
        self.gtk2_themes: List[str] = discover_gtk_themes(2)
        self.icon_themes: List[IconThemeInfo] = discover_icon_themes()
        self.cursor_themes: List[CursorThemeInfo] = discover_cursor_themes()
        self.login_wallpapers: List[Path] = discover_login_wallpapers()
        self.qt_styles: List[str] = discover_qt_styles()
        self.theme_packs: List[ThemePack] = discover_theme_packs(
            self.lxqt_themes,
            self.palettes,
            self.labwc_themes,
            self.gtk3_themes,
            self.gtk2_themes,
            self.icon_themes,
        )

        # Track selectable card widgets per category for highlight updates
        self._pack_cards: Dict[str, Gtk.Widget] = {}
        self._lxqt_cards: Dict[str, Gtk.Widget] = {}
        self._labwc_cards: Dict[str, Gtk.Widget] = {}
        self._icon_cards: Dict[str, Gtk.Widget] = {}
        self._cursor_cards: Dict[str, Gtk.Widget] = {}
        self._login_cards: Dict[str, Gtk.Widget] = {}
        self._palette_buttons: Dict[str, Gtk.ColorDialogButton] = {}
        self._palette_hex_labels: Dict[str, Gtk.Label] = {}
        self._user_presets_box: Optional[Gtk.Box] = None
        self._icons_loaded = False
        self._cursors_loaded = False
        self._login_thumbs_loaded = False

        # CSS
        provider = Gtk.CssProvider()
        provider.load_from_string(APP_CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self._build_ui()
        self._sync_controls_from_state()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # Top-level layout
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # Header bar
        hb = Gtk.HeaderBar()
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        t_lbl = Gtk.Label(label="LXQt Appearance")
        t_lbl.set_markup("<b>LXQt Appearance</b>")
        sub_lbl = Gtk.Label(label="LXQt  •  labwc  •  GTK  •  Icons & Cursors")
        sub_lbl.add_css_class("section-subtitle")
        title_box.append(t_lbl)
        title_box.append(sub_lbl)
        hb.set_title_widget(title_box)

        self.preview_toggle = Gtk.ToggleButton(label="Live Preview")
        self.preview_toggle.set_active(True)
        self.preview_toggle.connect("toggled", self._on_preview_toggled)
        hb.pack_end(self.preview_toggle)
        self.set_titlebar(hb)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        # Main horizontal split
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.set_vexpand(True)
        root.append(body)

        # Left sidebar
        self.sidebar = Gtk.ListBox()
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.set_size_request(205, -1)
        self.sidebar.add_css_class("sidebar-nav")
        self.sidebar.connect("row-selected", self._on_nav_selected)

        nav_items = [
            ("packs", "preferences-desktop-theme-symbolic", "Theme Packs"),
            ("lxqt", "preferences-desktop-color-symbolic", "LXQt & Palette"),
            ("labwc", "window-maximize-symbolic", "Window Frame"),
            ("gtk", "applications-graphics-symbolic", "GTK Themes"),
            ("icons", "folder-symbolic", "Icons"),
            ("cursors", "input-mouse-symbolic", "Cursors"),
            ("fonts", "preferences-desktop-font-symbolic", "Fonts"),
            ("login", "system-lock-screen-symbolic", "Login Screen"),
        ]
        self._nav_keys: List[str] = []
        for key, icon_name, label in nav_items:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            img = Gtk.Image.new_from_icon_name(icon_name)
            img.set_pixel_size(18)
            lbl = Gtk.Label(label=label, xalign=0)
            hbox.append(img)
            hbox.append(lbl)
            row.set_child(hbox)
            self.sidebar.append(row)
            self._nav_keys.append(key)

        body.append(self.sidebar)
        body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        # Right content column: collapsible live preview + stack
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right_col.set_hexpand(True)
        right_col.set_vexpand(True)
        body.append(right_col)

        self.preview_revealer = Gtk.Revealer()
        self.preview_revealer.set_reveal_child(True)
        self.preview_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        prev_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prev_wrap.set_margin_start(16)
        prev_wrap.set_margin_end(16)
        prev_wrap.set_margin_top(12)
        prev_wrap.set_margin_bottom(8)
        self.live_preview = DesktopLivePreview(
            lambda: self.state,
            lambda name: self.labwc_by_name.get(name),
            lambda name: self.lxqt_by_name.get(name),
        )
        prev_wrap.append(self.live_preview)
        self.preview_revealer.set_child(prev_wrap)
        right_col.append(self.preview_revealer)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)
        right_col.append(self.stack)

        # Build pages
        self.stack.add_named(self._build_packs_page(), "packs")
        self.stack.add_named(self._build_lxqt_page(), "lxqt")
        self.stack.add_named(self._build_labwc_page(), "labwc")
        self.stack.add_named(self._build_gtk_page(), "gtk")
        self.stack.add_named(self._build_icons_page(), "icons")
        self.stack.add_named(self._build_cursors_page(), "cursors")
        self.stack.add_named(self._build_fonts_page(), "fonts")
        self.stack.add_named(self._build_login_page(), "login")

        # Bottom action bar
        action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        action_bar.add_css_class("action-bar")
        self.status_label = Gtk.Label(xalign=0)
        self.status_label.set_hexpand(True)
        action_bar.append(self.status_label)

        self.revert_btn = Gtk.Button(label="Revert")
        self.revert_btn.connect("clicked", self._on_revert)
        action_bar.append(self.revert_btn)

        self.apply_btn = Gtk.Button(label="Apply Changes")
        self.apply_btn.add_css_class("suggested-action")
        self.apply_btn.connect("clicked", self._on_apply)
        action_bar.append(self.apply_btn)
        root.append(action_bar)

        # Select first sidebar row
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

    def _wrap_scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        sw.set_hexpand(True)
        child.set_margin_start(16)
        child.set_margin_end(16)
        child.set_margin_top(10)
        child.set_margin_bottom(16)
        sw.set_child(child)
        return sw

    def _page_header(self, title: str, subtitle: str) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t = Gtk.Label(label=title, xalign=0)
        t.add_css_class("section-title")
        s = Gtk.Label(label=subtitle, xalign=0)
        s.add_css_class("section-subtitle")
        s.set_wrap(True)
        box.append(t)
        box.append(s)
        return box

    # ------------------------------------------------------------------
    # Page 1: Coordinated Theme Packs + User Presets
    # ------------------------------------------------------------------

    def _build_packs_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "Theme Packs & Presets",
                "Apply a coordinated LXQt, Palette, Window Frame, GTK, and Icon theme in one click, or save your own mix.",
            )
        )

        # Save current preset row
        save_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_box.add_css_class("group-box")
        self.preset_name_entry = Gtk.Entry()
        self.preset_name_entry.set_placeholder_text("Save current configuration as preset...")
        self.preset_name_entry.set_hexpand(True)
        save_btn = Gtk.Button(label="Save Preset")
        save_btn.connect("clicked", self._on_save_preset)
        save_box.append(self.preset_name_entry)
        save_box.append(save_btn)
        page.append(save_box)

        # User presets container
        self._user_presets_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.append(self._user_presets_box)
        self._refresh_user_presets_ui()

        # Auto-detected theme packs
        heading = Gtk.Label(label=f"Detected Theme Packs ({len(self.theme_packs)})", xalign=0)
        heading.add_css_class("group-heading")
        page.append(heading)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(10)
        flow.set_row_spacing(10)
        flow.set_min_children_per_line(2)
        flow.set_max_children_per_line(3)
        flow.set_homogeneous(True)

        for pack in self.theme_packs:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.add_css_class("card")

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name_lbl = Gtk.Label(label=pack.name, xalign=0)
            name_lbl.set_markup(f"<b>{GLib.markup_escape_text(pack.name)}</b>")
            name_lbl.set_hexpand(True)
            top.append(name_lbl)
            card.append(top)

            if pack.labwc_info:
                card.append(make_labwc_mini_preview(pack.labwc_info, width=210, height=54))
            if pack.palette_colors:
                pc = pack.palette_colors
                card.append(
                    make_palette_strip(
                        [
                            pc["window_color"],
                            pc["base_color"],
                            pc["highlight_color"],
                            pc["link_color"],
                            pc["tooltip_base_color"],
                            pc["text_color"],
                        ],
                        width=210,
                        height=18,
                    )
                )

            pills = Gtk.FlowBox()
            pills.set_selection_mode(Gtk.SelectionMode.NONE)
            pills.set_column_spacing(4)
            pills.set_row_spacing(4)
            for tag, present in [
                ("LXQt", pack.lxqt_theme),
                ("Palette", pack.palette_name),
                ("Frame", pack.labwc_theme),
                ("GTK", pack.gtk3_theme),
                ("Icons", pack.icon_theme),
            ]:
                if present:
                    pills.append(_make_pill(tag))
            card.append(pills)

            btn = Gtk.Button(label="Load Pack")
            btn.connect("clicked", lambda _b, p=pack: self._apply_theme_pack(p))
            card.append(btn)

            self._pack_cards[pack.name] = card
            flow.append(card)

        page.append(flow)
        return self._wrap_scroll(page)

    def _refresh_user_presets_ui(self) -> None:
        if self._user_presets_box is None:
            return
        while (child := self._user_presets_box.get_first_child()) is not None:
            self._user_presets_box.remove(child)
        presets = load_user_presets()
        if not presets:
            return
        heading = Gtk.Label(label=f"Your Saved Presets ({len(presets)})", xalign=0)
        heading.add_css_class("group-heading")
        self._user_presets_box.append(heading)

        for name, data in sorted(presets.items(), key=lambda kv: kv[0].lower()):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.add_css_class("card")
            lbl = Gtk.Label(xalign=0)
            lbl.set_markup(
                f"<b>{GLib.markup_escape_text(name)}</b>  "
                f"<span alpha='65%'>{GLib.markup_escape_text(data.get('lxqt_theme', ''))} / "
                f"{GLib.markup_escape_text(data.get('labwc_theme', ''))} / "
                f"{GLib.markup_escape_text(data.get('icon_theme', ''))}</span>"
            )
            lbl.set_hexpand(True)
            row.append(lbl)

            load_btn = Gtk.Button(label="Load")
            load_btn.connect("clicked", lambda _b, d=data: self._load_user_preset(d))
            del_btn = Gtk.Button(icon_name="user-trash-symbolic")
            del_btn.set_tooltip_text("Delete preset")
            del_btn.connect("clicked", lambda _b, n=name: self._on_delete_preset(n))
            row.append(load_btn)
            row.append(del_btn)
            self._user_presets_box.append(row)

    # ------------------------------------------------------------------
    # Page 2: LXQt Theme, Qt Style & Palette Editor
    # ------------------------------------------------------------------

    def _build_lxqt_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "LXQt Theme, Qt Style & Color Palette",
                "Customize the LXQt panel/shell theme, Qt widget style, toolbar appearance, and full color palette.",
            )
        )

        # LXQt Themes grid
        lx_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lx_box.add_css_class("group-box")
        lx_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lx_t = self._group_title("LXQt Desktop Theme")
        lx_t.set_hexpand(True)
        lx_hdr.append(lx_t)
        self.sync_palette_chk = Gtk.CheckButton(label="Also load matching Qt palette")
        self.sync_palette_chk.set_active(True)
        lx_hdr.append(self.sync_palette_chk)
        lx_box.append(lx_hdr)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_min_children_per_line(3)
        flow.set_max_children_per_line(4)
        flow.set_homogeneous(True)

        for lt in self.lxqt_themes:
            btn = Gtk.Button()
            btn.add_css_class("card")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            lbl = Gtk.Label(label=lt.name, xalign=0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            inner.append(lbl)
            if lt.preview_colors:
                inner.append(make_palette_strip(lt.preview_colors, width=120, height=14))
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, name=lt.name: self._set_lxqt_theme(name))
            self._lxqt_cards[lt.name] = btn
            flow.append(btn)

        lx_box.append(flow)
        page.append(lx_box)

        # Qt Widget Style & Toolbar
        qt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        qt_box.add_css_class("group-box")
        qt_box.append(self._group_title("Qt Widget Style & Toolbars"))

        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        grid.attach(Gtk.Label(label="Qt Widget Style", xalign=0), 0, 0, 1, 1)
        self.qt_style_dd = Gtk.DropDown.new_from_strings(self.qt_styles)
        self.qt_style_dd.set_hexpand(True)
        self.qt_style_dd.connect("notify::selected", self._on_qt_style_changed)
        grid.attach(self.qt_style_dd, 1, 0, 1, 1)

        grid.attach(Gtk.Label(label="Toolbar Button Style", xalign=0), 0, 1, 1, 1)
        self.toolbar_style_dd = Gtk.DropDown.new_from_strings([x[1] for x in TOOLBAR_STYLES])
        self.toolbar_style_dd.connect("notify::selected", self._on_toolbar_style_changed)
        grid.attach(self.toolbar_style_dd, 1, 1, 1, 1)

        grid.attach(Gtk.Label(label="Toolbar Icon Size", xalign=0), 0, 2, 1, 1)
        self.toolbar_size_spin = Gtk.SpinButton.new_with_range(12, 48, 2)
        self.toolbar_size_spin.connect("value-changed", self._on_toolbar_size_changed)
        grid.attach(self.toolbar_size_spin, 1, 2, 1, 1)

        qt_box.append(grid)
        page.append(qt_box)

        # Palette presets & 10-role color editor
        pal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        pal_box.add_css_class("group-box")

        pal_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl = self._group_title("Qt Color Palette")
        lbl.set_hexpand(True)
        pal_hdr.append(lbl)

        pal_names = ["Load preset palette..."] + [p.name for p in self.palettes]
        self.palette_dd = Gtk.DropDown.new_from_strings(pal_names)
        self.palette_dd.connect("notify::selected", self._on_palette_preset_selected)
        pal_hdr.append(self.palette_dd)
        pal_box.append(pal_hdr)

        pgrid = Gtk.Grid(column_spacing=18, row_spacing=8)
        color_dialog = Gtk.ColorDialog()
        color_dialog.set_with_alpha(False)
        for idx, (key, title) in enumerate(PALETTE_KEYS):
            col_i = (idx % 2) * 3
            row_i = idx // 2
            cb = Gtk.ColorDialogButton.new(color_dialog)
            cb.connect("notify::rgba", self._on_palette_color_changed, key)
            name_l = Gtk.Label(label=title, xalign=0)
            name_l.set_hexpand(True)
            hex_l = Gtk.Label(label="#000000", xalign=1)
            hex_l.add_css_class("mono-val")
            pgrid.attach(cb, col_i, row_i, 1, 1)
            pgrid.attach(name_l, col_i + 1, row_i, 1, 1)
            pgrid.attach(hex_l, col_i + 2, row_i, 1, 1)
            self._palette_buttons[key] = cb
            self._palette_hex_labels[key] = hex_l

        pal_box.append(pgrid)
        page.append(pal_box)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------
    # Page 3: labwc Window Frame
    # ------------------------------------------------------------------

    def _build_labwc_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "Window Frame (labwc)",
                "Choose your labwc/Openbox titlebar theme, corner radius, and drop shadows. Reconfigures live.",
            )
        )

        # Geometry & Shadow controls
        opts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        opts.add_css_class("group-box")
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)

        grid.attach(Gtk.Label(label="Corner Radius (px)", xalign=0), 0, 0, 1, 1)
        cr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.corner_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 24, 1)
        self.corner_scale.set_hexpand(True)
        self.corner_scale.set_draw_value(False)
        self.corner_scale.connect("value-changed", self._on_corner_radius_changed)
        self.corner_val_lbl = Gtk.Label(label="8 px")
        self.corner_val_lbl.add_css_class("mono-val")
        cr_box.append(self.corner_scale)
        cr_box.append(self.corner_val_lbl)
        grid.attach(cr_box, 1, 0, 1, 1)

        grid.attach(Gtk.Label(label="Window Drop Shadows", xalign=0), 0, 1, 1, 1)
        sh_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.shadows_switch = Gtk.Switch()
        self.shadows_switch.set_halign(Gtk.Align.START)
        self.shadows_switch.connect("state-set", self._on_shadows_toggled)
        sh_box.append(self.shadows_switch)
        grid.attach(sh_box, 1, 1, 1, 1)

        opts.append(grid)
        page.append(opts)

        # Search bar
        self.labwc_search = Gtk.SearchEntry()
        self.labwc_search.set_placeholder_text(f"Filter {len(self.labwc_themes)} window themes...")
        self.labwc_search.connect("search-changed", self._on_labwc_filter)
        page.append(self.labwc_search)

        self.labwc_flow = Gtk.FlowBox()
        self.labwc_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.labwc_flow.set_column_spacing(10)
        self.labwc_flow.set_row_spacing(10)
        self.labwc_flow.set_min_children_per_line(2)
        self.labwc_flow.set_max_children_per_line(3)
        self.labwc_flow.set_homogeneous(True)

        for info in self.labwc_themes:
            btn = Gtk.Button()
            btn.add_css_class("card")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            inner.append(make_labwc_mini_preview(info, width=190, height=56))
            lbl = Gtk.Label(label=info.name, xalign=0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            inner.append(lbl)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, n=info.name: self._set_labwc_theme(n))
            self._labwc_cards[info.name] = btn
            self.labwc_flow.append(btn)

        page.append(self.labwc_flow)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------
    # Page 4: GTK Themes
    # ------------------------------------------------------------------

    def _build_gtk_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "GTK Themes",
                "Keep GTK 3, GTK 2, and Wayland/gsettings apps visually consistent with LXQt.",
            )
        )

        ctrl_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        ctrl_box.add_css_class("group-box")
        lbl = Gtk.Label(label="Sync GTK theme, icons, cursor, and font on Apply", xalign=0)
        lbl.set_hexpand(True)
        self.gtk_sync_switch = Gtk.Switch()
        self.gtk_sync_switch.connect("state-set", self._on_gtk_sync_toggled)
        ctrl_box.append(lbl)
        ctrl_box.append(self.gtk_sync_switch)
        page.append(ctrl_box)

        gbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        gbox.add_css_class("group-box")

        grid = Gtk.Grid(column_spacing=16, row_spacing=12)
        grid.attach(Gtk.Label(label="GTK 3 Theme", xalign=0), 0, 0, 1, 1)
        self.gtk3_dd = Gtk.DropDown.new_from_strings(self.gtk3_themes or ["Adwaita"])
        self.gtk3_dd.set_enable_search(True)
        self.gtk3_dd.set_hexpand(True)
        self.gtk3_dd.connect("notify::selected", self._on_gtk3_changed)
        grid.attach(self.gtk3_dd, 1, 0, 1, 1)

        grid.attach(Gtk.Label(label="GTK 2 Theme", xalign=0), 0, 1, 1, 1)
        self.gtk2_dd = Gtk.DropDown.new_from_strings(self.gtk2_themes or ["Adwaita"])
        self.gtk2_dd.set_enable_search(True)
        self.gtk2_dd.set_hexpand(True)
        self.gtk2_dd.connect("notify::selected", self._on_gtk2_changed)
        grid.attach(self.gtk2_dd, 1, 1, 1, 1)

        gbox.append(grid)

        match_btn = Gtk.Button(label="Match Current LXQt Theme (where available)")
        match_btn.set_halign(Gtk.Align.START)
        match_btn.connect("clicked", self._on_match_gtk_to_lxqt)
        gbox.append(match_btn)
        page.append(gbox)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------
    # Page 5: Icons (with lazy-loaded real icon previews)
    # ------------------------------------------------------------------

    def _build_icons_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.append(
            self._page_header(
                "Icon Theme",
                "Searchable icon themes with live folder, app, and system icon previews.",
            )
        )

        self.icon_search = Gtk.SearchEntry()
        self.icon_search.set_placeholder_text(f"Filter {len(self.icon_themes)} icon themes...")
        self.icon_search.connect("search-changed", self._on_icon_filter)
        page.append(self.icon_search)

        self.icon_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._icon_preview_holders: List[tuple[IconThemeInfo, Gtk.Box]] = []

        for it in self.icon_themes:
            btn = Gtk.Button()
            btn.add_css_class("card")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            meta.set_hexpand(True)
            title_l = Gtk.Label(xalign=0)
            title_l.set_markup(f"<b>{GLib.markup_escape_text(it.display_name)}</b>")
            sub_l = Gtk.Label(label=it.comment or it.name, xalign=0)
            sub_l.add_css_class("section-subtitle")
            sub_l.set_ellipsize(Pango.EllipsizeMode.END)
            meta.append(title_l)
            meta.append(sub_l)
            row.append(meta)

            strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            strip.set_valign(Gtk.Align.CENTER)
            row.append(strip)
            self._icon_preview_holders.append((it, strip))

            btn.set_child(row)
            btn.connect("clicked", lambda _b, name=it.name: self._set_icon_theme(name))
            self._icon_cards[it.name] = btn
            self.icon_list_box.append(btn)

        page.append(self.icon_list_box)
        return self._wrap_scroll(page)

    def _populate_icon_previews_lazy(self) -> None:
        if self._icons_loaded:
            return
        self._icons_loaded = True
        items = list(self._icon_preview_holders)
        idx = [0]

        def step() -> bool:
            end = min(idx[0] + 6, len(items))
            for i in range(idx[0], end):
                info, strip = items[i]
                paths = find_sample_icons(info.path)
                for p in paths:
                    if p is None:
                        continue
                    tex = load_icon_texture(p, size=26)
                    if tex is not None:
                        pic = Gtk.Picture.new_for_paintable(tex)
                        pic.set_size_request(26, 26)
                        pic.set_can_shrink(True)
                        strip.append(pic)
            idx[0] = end
            return idx[0] < len(items)

        GLib.idle_add(step)

    # ------------------------------------------------------------------
    # Page 6: Cursors (with real rendered Xcursor previews)
    # ------------------------------------------------------------------

    def _build_cursors_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.append(
            self._page_header(
                "Cursor Theme & Size",
                "Synced across LXQt session, GTK 3, GTK 2, ~/.icons/default, and gsettings.",
            )
        )

        # Size selector
        sz_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        sz_box.add_css_class("group-box")
        sz_box.append(Gtk.Label(label="Cursor Size (px)", xalign=0))
        self.cursor_size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 16, 48, 4)
        self.cursor_size_scale.set_hexpand(True)
        self.cursor_size_scale.set_draw_value(False)
        for mark in (16, 24, 32, 48):
            self.cursor_size_scale.add_mark(mark, Gtk.PositionType.BOTTOM, str(mark))
        self.cursor_size_scale.connect("value-changed", self._on_cursor_size_changed)
        self.cursor_size_lbl = Gtk.Label(label="24 px")
        self.cursor_size_lbl.add_css_class("mono-val")
        sz_box.append(self.cursor_size_scale)
        sz_box.append(self.cursor_size_lbl)
        page.append(sz_box)

        self.cursor_search = Gtk.SearchEntry()
        self.cursor_search.set_placeholder_text(f"Filter {len(self.cursor_themes)} cursor themes...")
        self.cursor_search.connect("search-changed", self._on_cursor_filter)
        page.append(self.cursor_search)

        self.cursor_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._cursor_preview_holders: List[tuple[CursorThemeInfo, Gtk.Box]] = []

        for ct in self.cursor_themes:
            btn = Gtk.Button()
            btn.add_css_class("card")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

            lbl = Gtk.Label(xalign=0)
            lbl.set_markup(f"<b>{GLib.markup_escape_text(ct.display_name)}</b>")
            lbl.set_hexpand(True)
            row.append(lbl)

            strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            strip.set_valign(Gtk.Align.CENTER)
            row.append(strip)
            self._cursor_preview_holders.append((ct, strip))

            btn.set_child(row)
            btn.connect("clicked", lambda _b, name=ct.name: self._set_cursor_theme(name))
            self._cursor_cards[ct.name] = btn
            self.cursor_list_box.append(btn)

        page.append(self.cursor_list_box)
        return self._wrap_scroll(page)

    def _populate_cursor_previews_lazy(self) -> None:
        if self._cursors_loaded:
            return
        self._cursors_loaded = True
        items = list(self._cursor_preview_holders)
        idx = [0]

        def step() -> bool:
            end = min(idx[0] + 6, len(items))
            for i in range(idx[0], end):
                info, strip = items[i]
                for names in SAMPLE_CURSORS:
                    tex = load_xcursor_texture(info.cursors_dir, names, target_size=28)
                    if tex is not None:
                        pic = Gtk.Picture.new_for_paintable(tex)
                        pic.set_size_request(28, 28)
                        pic.set_can_shrink(True)
                        strip.append(pic)
            idx[0] = end
            return idx[0] < len(items)

        GLib.idle_add(step)

    # ------------------------------------------------------------------
    # Page 7: Fonts (System UI + labwc)
    # ------------------------------------------------------------------

    def _build_fonts_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "Fonts",
                "Set your system UI font (Qt + GTK) and labwc window titlebar, menu, and OSD fonts.",
            )
        )

        # System UI font
        ui_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ui_box.add_css_class("group-box")
        ui_box.append(self._group_title("System UI Font (Qt & GTK)"))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.ui_font_btn = Gtk.FontDialogButton.new(Gtk.FontDialog())
        self.ui_font_btn.connect("notify::font-desc", self._on_ui_font_changed)
        row.append(self.ui_font_btn)
        self.ui_font_specimen = Gtk.Label(
            label="The quick brown fox jumps over the lazy dog — 0123456789", xalign=0
        )
        self.ui_font_specimen.set_hexpand(True)
        self.ui_font_specimen.set_ellipsize(Pango.EllipsizeMode.END)
        row.append(self.ui_font_specimen)
        ui_box.append(row)
        page.append(ui_box)

        # labwc fonts
        lw_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        lw_box.add_css_class("group-box")
        lw_box.append(self._group_title("labwc Window & Menu Fonts"))

        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        self._labwc_font_btns: Dict[str, Gtk.FontDialogButton] = {}
        font_rows = [
            ("labwc_font_active", "Active Window Titlebar"),
            ("labwc_font_inactive", "Inactive Window Titlebar"),
            ("labwc_font_menu", "Root / Window Menu"),
            ("labwc_font_osd", "On-Screen Display (Alt-Tab)"),
        ]
        for r_idx, (attr, title) in enumerate(font_rows):
            grid.attach(Gtk.Label(label=title, xalign=0), 0, r_idx, 1, 1)
            fb = Gtk.FontDialogButton.new(Gtk.FontDialog())
            fb.set_hexpand(True)
            fb.connect("notify::font-desc", self._on_labwc_font_changed, attr)
            grid.attach(fb, 1, r_idx, 1, 1)
            self._labwc_font_btns[attr] = fb

        lw_box.append(grid)
        page.append(lw_box)
        return self._wrap_scroll(page)

    # ------------------------------------------------------------------
    # Page 8: Login Screen (LightDM GTK Greeter)
    # ------------------------------------------------------------------

    def _build_login_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        page.append(
            self._page_header(
                "Login Screen (LightDM)",
                "Choose a background image or solid color for the LightDM login screen. "
                "Images from your home folder are automatically copied to /usr/share/backgrounds/ on Apply.",
            )
        )

        # Live login screen mockup
        self.login_preview = LoginScreenPreview(lambda: self.state.login_background)
        page.append(self.login_preview)

        # Current selection & picker bar
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("group-box")

        self.login_path_lbl = Gtk.Label(xalign=0)
        self.login_path_lbl.add_css_class("mono-val")
        self.login_path_lbl.set_hexpand(True)
        self.login_path_lbl.set_ellipsize(Pango.EllipsizeMode.START)
        bar.append(self.login_path_lbl)

        browse_btn = Gtk.Button(label="Browse Image...")
        browse_btn.connect("clicked", self._on_browse_login_image)
        bar.append(browse_btn)

        cd = Gtk.ColorDialog()
        cd.set_with_alpha(False)
        self.login_color_btn = Gtk.ColorDialogButton.new(cd)
        self.login_color_btn.set_tooltip_text("Use a solid background color")
        self.login_color_btn.connect("notify::rgba", self._on_login_color_chosen)
        bar.append(self.login_color_btn)
        page.append(bar)

        # Searchable wallpaper gallery
        self.login_search = Gtk.SearchEntry()
        self.login_search.set_placeholder_text(f"Filter {len(self.login_wallpapers)} wallpapers...")
        self.login_search.connect("search-changed", self._on_login_filter)
        page.append(self.login_search)

        self.login_flow = Gtk.FlowBox()
        self.login_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.login_flow.set_column_spacing(10)
        self.login_flow.set_row_spacing(10)
        self.login_flow.set_min_children_per_line(2)
        self.login_flow.set_max_children_per_line(4)
        self.login_flow.set_homogeneous(True)

        self._login_thumb_holders: List[tuple[Path, Gtk.Box]] = []
        for wp in self.login_wallpapers:
            btn = Gtk.Button()
            btn.add_css_class("card")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            holder.set_size_request(160, 92)
            holder.set_halign(Gtk.Align.CENTER)
            inner.append(holder)

            lbl = Gtk.Label(label=wp.name, xalign=0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            inner.append(lbl)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, p=str(wp): self._set_login_background(p))
            self._login_cards[str(wp)] = btn
            self._login_thumb_holders.append((wp, holder))
            self.login_flow.append(btn)

        page.append(self.login_flow)
        return self._wrap_scroll(page)

    def _populate_login_thumbs_lazy(self) -> None:
        if self._login_thumbs_loaded:
            return
        self._login_thumbs_loaded = True
        items = list(self._login_thumb_holders)
        idx = [0]

        def step() -> bool:
            end = min(idx[0] + 4, len(items))
            for i in range(idx[0], end):
                wp, holder = items[i]
                tex = load_wallpaper_thumbnail(wp, width=160, height=92)
                if tex is not None:
                    pic = Gtk.Picture.new_for_paintable(tex)
                    pic.set_size_request(160, 92)
                    pic.set_can_shrink(True)
                    holder.append(pic)
            idx[0] = end
            return idx[0] < len(items)

        GLib.idle_add(step)

    def _group_title(self, text: str) -> Gtk.Label:
        l = Gtk.Label(label=text, xalign=0)
        l.add_css_class("group-heading")
        return l

    # ------------------------------------------------------------------
    # State <-> UI synchronization
    # ------------------------------------------------------------------

    def _sync_controls_from_state(self) -> None:
        self._suppress_sync = True
        try:
            # Card selection highlights
            for name, w in self._lxqt_cards.items():
                self._set_selected_css(w, name == self.state.lxqt_theme)
            for name, w in self._labwc_cards.items():
                self._set_selected_css(w, name == self.state.labwc_theme)
            for name, w in self._icon_cards.items():
                self._set_selected_css(w, name == self.state.icon_theme)
            for name, w in self._cursor_cards.items():
                self._set_selected_css(w, name == self.state.cursor_theme)
            for path_s, w in self._login_cards.items():
                self._set_selected_css(w, path_s == self.state.login_background)
            for name, w in self._pack_cards.items():
                self._set_selected_css(
                    w, name == self.state.lxqt_theme and name == self.state.labwc_theme
                )

            # Qt style & toolbar
            self._select_dropdown(self.qt_style_dd, self.qt_styles, self.state.qt_style)
            tb_keys = [x[0] for x in TOOLBAR_STYLES]
            self._select_dropdown(self.toolbar_style_dd, tb_keys, self.state.tool_button_style)
            self.toolbar_size_spin.set_value(self.state.tool_bar_icon_size)

            # Palette buttons
            for key, _ in PALETTE_KEYS:
                hex_c = self.state.palette.get(key, DEFAULT_PALETTE[key])
                self._palette_buttons[key].set_rgba(_rgba_from_hex(hex_c))
                self._palette_hex_labels[key].set_text(hex_c)

            # labwc geometry
            self.corner_scale.set_value(self.state.labwc_corner_radius)
            self.corner_val_lbl.set_text(f"{self.state.labwc_corner_radius} px")
            self.shadows_switch.set_active(self.state.labwc_drop_shadows)

            # GTK
            self.gtk_sync_switch.set_active(self.state.control_gtk)
            self._select_dropdown(self.gtk3_dd, self.gtk3_themes, self.state.gtk3_theme)
            self._select_dropdown(self.gtk2_dd, self.gtk2_themes, self.state.gtk2_theme)

            # Cursor size
            self.cursor_size_scale.set_value(self.state.cursor_size)
            self.cursor_size_lbl.set_text(f"{self.state.cursor_size} px")

            # System UI font
            fam, sz, wt, sl = qt_font_to_display(self.state.qt_font)
            desc = Pango.FontDescription.from_string(
                f"{fam} {'Bold' if wt == 'bold' else ''} {'Italic' if sl == 'italic' else ''} {sz}"
            )
            self.ui_font_btn.set_font_desc(desc)
            self.ui_font_specimen.set_markup(
                f'<span font_desc="{GLib.markup_escape_text(desc.to_string())}">'
                "The quick brown fox jumps over the lazy dog — 0123456789</span>"
            )

            # labwc fonts
            for attr, fb in self._labwc_font_btns.items():
                lf: LabwcFont = getattr(self.state, attr)
                ld = Pango.FontDescription.from_string(
                    f"{lf.name} {'Bold' if lf.weight == 'bold' else ''} {'Italic' if lf.slant == 'italic' else ''} {lf.size}"
                )
                fb.set_font_desc(ld)

            # Login screen
            self.login_path_lbl.set_text(self.state.login_background or "(not set)")
            if self.state.login_background.startswith("#"):
                self.login_color_btn.set_rgba(_rgba_from_hex(self.state.login_background))
            self.login_preview.queue_draw()

            self.live_preview.queue_draw()
        finally:
            self._suppress_sync = False

    def _set_selected_css(self, w: Gtk.Widget, selected: bool) -> None:
        if selected:
            w.add_css_class("card-selected")
        else:
            w.remove_css_class("card-selected")

    def _select_dropdown(self, dd: Gtk.DropDown, items: List[str], value: str) -> None:
        low = value.lower()
        for i, item in enumerate(items):
            if item.lower() == low:
                dd.set_selected(i)
                return

    def _count_changes(self) -> int:
        a = self.saved_state.to_dict()
        b = self.state.to_dict()
        return sum(1 for k in a if a[k] != b[k])

    def _update_status_bar(self, flash_msg: Optional[str] = None) -> None:
        if flash_msg:
            self.status_label.set_markup(f"<b>{GLib.markup_escape_text(flash_msg)}</b>")
        else:
            n = self._count_changes()
            if n == 0:
                self.status_label.set_text("All settings match current desktop")
            else:
                self.status_label.set_markup(
                    f"<b>{n}</b> unsaved {'change' if n == 1 else 'changes'} ready to apply"
                )
        dirty = self._count_changes() > 0
        self.revert_btn.set_sensitive(dirty)
        self.apply_btn.set_sensitive(True)

    def _mark_changed(self) -> None:
        self.live_preview.queue_draw()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def _on_nav_selected(self, _lb, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        key = self._nav_keys[row.get_index()]
        self.stack.set_visible_child_name(key)
        # Login Screen has its own dedicated preview; keep desktop preview synced to toggle elsewhere
        if key == "login":
            self.preview_revealer.set_reveal_child(False)
            self._populate_login_thumbs_lazy()
        else:
            self.preview_revealer.set_reveal_child(self.preview_toggle.get_active())
        if key == "icons":
            self._populate_icon_previews_lazy()
        elif key == "cursors":
            self._populate_cursor_previews_lazy()

    def _on_preview_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.preview_revealer.set_reveal_child(btn.get_active())

    def _apply_theme_pack(self, pack: ThemePack) -> None:
        if pack.lxqt_theme:
            self.state.lxqt_theme = pack.lxqt_theme
        if pack.palette_colors:
            self.state.palette = dict(pack.palette_colors)
        if pack.labwc_theme:
            self.state.labwc_theme = pack.labwc_theme
        if pack.gtk3_theme:
            self.state.gtk3_theme = pack.gtk3_theme
        if pack.gtk2_theme:
            self.state.gtk2_theme = pack.gtk2_theme
        if pack.icon_theme:
            self.state.icon_theme = pack.icon_theme
        self._sync_controls_from_state()
        self._update_status_bar(f"Loaded theme pack '{pack.name}' — click Apply Changes to activate")

    def _on_save_preset(self, _btn) -> None:
        name = self.preset_name_entry.get_text().strip()
        if not name:
            self._update_status_bar("Enter a preset name first")
            return
        save_user_preset(name, self.state)
        self.preset_name_entry.set_text("")
        self._refresh_user_presets_ui()
        self._update_status_bar(f"Saved preset '{name}'")

    def _load_user_preset(self, data: dict) -> None:
        self.state = AppearanceState.from_dict(data)
        self._sync_controls_from_state()
        self._update_status_bar("Loaded saved preset — click Apply Changes to activate")

    def _on_delete_preset(self, name: str) -> None:
        delete_user_preset(name)
        self._refresh_user_presets_ui()
        self._update_status_bar(f"Deleted preset '{name}'")

    def _set_lxqt_theme(self, name: str) -> None:
        self.state.lxqt_theme = name
        if self.sync_palette_chk.get_active():
            pal = self.palettes_by_low.get(name.lower())
            if pal is not None:
                self.state.palette = dict(pal.colors)
        self._sync_controls_from_state()
        self._mark_changed()

    def _on_qt_style_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_sync:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self.qt_styles):
            self.state.qt_style = self.qt_styles[idx]
            self._mark_changed()

    def _on_toolbar_style_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_sync:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(TOOLBAR_STYLES):
            self.state.tool_button_style = TOOLBAR_STYLES[idx][0]
            self._mark_changed()

    def _on_toolbar_size_changed(self, spin: Gtk.SpinButton) -> None:
        if self._suppress_sync:
            return
        self.state.tool_bar_icon_size = int(spin.get_value())
        self._mark_changed()

    def _on_palette_preset_selected(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_sync:
            return
        idx = dd.get_selected()
        if idx > 0 and idx - 1 < len(self.palettes):
            self.state.palette = dict(self.palettes[idx - 1].colors)
            self._sync_controls_from_state()
            self._mark_changed()

    def _on_palette_color_changed(self, btn: Gtk.ColorDialogButton, _pspec, key: str) -> None:
        if self._suppress_sync:
            return
        hx = _hex_from_rgba(btn.get_rgba())
        self.state.palette[key] = hx
        self._palette_hex_labels[key].set_text(hx)
        self._mark_changed()

    def _set_labwc_theme(self, name: str) -> None:
        self.state.labwc_theme = name
        self._sync_controls_from_state()
        self._mark_changed()

    def _on_corner_radius_changed(self, scale: Gtk.Scale) -> None:
        if self._suppress_sync:
            return
        val = int(round(scale.get_value()))
        self.state.labwc_corner_radius = val
        self.corner_val_lbl.set_text(f"{val} px")
        self._mark_changed()

    def _on_shadows_toggled(self, _sw: Gtk.Switch, state: bool) -> bool:
        if not self._suppress_sync:
            self.state.labwc_drop_shadows = state
            self._mark_changed()
        return False

    def _on_labwc_filter(self, entry: Gtk.SearchEntry) -> None:
        q = entry.get_text().strip().lower()
        for name, w in self._labwc_cards.items():
            w.get_parent().set_visible(not q or q in name.lower())

    def _on_gtk_sync_toggled(self, _sw: Gtk.Switch, state: bool) -> bool:
        if not self._suppress_sync:
            self.state.control_gtk = state
            self._mark_changed()
        return False

    def _on_gtk3_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_sync:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self.gtk3_themes):
            self.state.gtk3_theme = self.gtk3_themes[idx]
            self._mark_changed()

    def _on_gtk2_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_sync:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self.gtk2_themes):
            self.state.gtk2_theme = self.gtk2_themes[idx]
            self._mark_changed()

    def _on_match_gtk_to_lxqt(self, _btn) -> None:
        target = self.state.lxqt_theme.lower()
        matched = []
        for g3 in self.gtk3_themes:
            if g3.lower() == target:
                self.state.gtk3_theme = g3
                matched.append("GTK 3")
                break
        for g2 in self.gtk2_themes:
            if g2.lower() == target:
                self.state.gtk2_theme = g2
                matched.append("GTK 2")
                break
        self._sync_controls_from_state()
        if matched:
            self._update_status_bar(f"Matched {', '.join(matched)} to '{self.state.lxqt_theme}'")
        else:
            self._update_status_bar(f"No GTK theme named '{self.state.lxqt_theme}' found")

    def _set_icon_theme(self, name: str) -> None:
        self.state.icon_theme = name
        self._sync_controls_from_state()
        self._mark_changed()

    def _on_icon_filter(self, entry: Gtk.SearchEntry) -> None:
        q = entry.get_text().strip().lower()
        for it in self.icon_themes:
            w = self._icon_cards[it.name]
            w.set_visible(not q or q in it.name.lower() or q in it.display_name.lower())

    def _set_cursor_theme(self, name: str) -> None:
        self.state.cursor_theme = name
        self._sync_controls_from_state()
        self._mark_changed()

    def _on_cursor_size_changed(self, scale: Gtk.Scale) -> None:
        if self._suppress_sync:
            return
        val = int(round(scale.get_value()))
        self.state.cursor_size = val
        self.cursor_size_lbl.set_text(f"{val} px")
        self._mark_changed()

    def _on_cursor_filter(self, entry: Gtk.SearchEntry) -> None:
        q = entry.get_text().strip().lower()
        for ct in self.cursor_themes:
            w = self._cursor_cards[ct.name]
            w.set_visible(not q or q in ct.name.lower() or q in ct.display_name.lower())

    def _on_ui_font_changed(self, btn: Gtk.FontDialogButton, _pspec) -> None:
        if self._suppress_sync:
            return
        desc = btn.get_font_desc()
        if desc is None:
            return
        fam = desc.get_family() or "Sans"
        sz = max(6, int(round(desc.get_size() / Pango.SCALE)))
        wt = "bold" if desc.get_weight() >= Pango.Weight.SEMIBOLD else "normal"
        sl = "italic" if desc.get_style() != Pango.Style.NORMAL else "normal"
        self.state.qt_font = display_to_qt_font(fam, sz, wt, sl)
        self.ui_font_specimen.set_markup(
            f'<span font_desc="{GLib.markup_escape_text(desc.to_string())}">'
            "The quick brown fox jumps over the lazy dog — 0123456789</span>"
        )
        self._mark_changed()

    def _on_labwc_font_changed(self, btn: Gtk.FontDialogButton, _pspec, attr: str) -> None:
        if self._suppress_sync:
            return
        desc = btn.get_font_desc()
        if desc is None:
            return
        fam = desc.get_family() or "sans"
        sz = max(6, int(round(desc.get_size() / Pango.SCALE)))
        wt = "bold" if desc.get_weight() >= Pango.Weight.SEMIBOLD else "normal"
        sl = "italic" if desc.get_style() != Pango.Style.NORMAL else "normal"
        setattr(self.state, attr, LabwcFont(fam, sz, sl, wt))
        self._mark_changed()

    def _set_login_background(self, value: str) -> None:
        self.state.login_background = value
        self._sync_controls_from_state()
        self._mark_changed()

    def _on_browse_login_image(self, _btn) -> None:
        dlg = Gtk.FileDialog()
        dlg.set_title("Choose Login Screen Image")
        img_filter = Gtk.FileFilter()
        img_filter.set_name("Images")
        img_filter.add_mime_type("image/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(img_filter)
        dlg.set_filters(filters)
        dlg.set_default_filter(img_filter)
        start_dir = Path.home() / "Pictures" / "backgrounds" / "curated"
        if not start_dir.is_dir():
            start_dir = Path.home() / "Pictures"
        if start_dir.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(start_dir)))

        def on_done(dialog: Gtk.FileDialog, res) -> None:
            try:
                f = dialog.open_finish(res)
                if f is not None and f.get_path():
                    self._set_login_background(f.get_path())
            except Exception:
                pass

        dlg.open(self, None, on_done)

    def _on_login_color_chosen(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._suppress_sync:
            return
        self._set_login_background(_hex_from_rgba(btn.get_rgba()))

    def _on_login_filter(self, entry: Gtk.SearchEntry) -> None:
        q = entry.get_text().strip().lower()
        for wp in self.login_wallpapers:
            w = self._login_cards[str(wp)]
            w.get_parent().set_visible(not q or q in wp.name.lower())

    def _on_revert(self, _btn) -> None:
        self.state = self.saved_state.clone()
        self._sync_controls_from_state()
        self._update_status_bar("Reverted unsaved changes")

    def _on_apply(self, _btn) -> None:
        notes = apply_state(self.state)
        self.saved_state = self.state.clone()
        self._sync_controls_from_state()
        self._update_status_bar("Applied: " + " • ".join(notes))


class AppearanceApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="io.github.zelder_bit.lxqt_appearance",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = AppearanceWindow(self)
        win.present()


def main() -> int:
    app = AppearanceApp()
    return app.run(None)
