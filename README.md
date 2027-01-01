# lxqt-appearance

A modern GTK 4 appearance manager for **LXQt + labwc** that unifies theme management with live visual previews.

## Features

- **Theme Packs & Custom Presets**: Auto-detects coordinated multi-component themes (LXQt + Qt Palette + labwc Window Frame + GTK + Icon theme) for one-click switching, plus saving/loading your own custom presets (`~/.config/lxqt-appearance/presets.json`).
- **Live Desktop Preview**: Real-time Cairo/Pango mockup combining your active labwc titlebar theme, corner radius, drop shadows, Qt color palette, and system UI font before you apply.
- **LXQt & Qt Palette Editor**: Visual LXQt theme cards, Qt widget style & toolbar controls, preset palette loader, and interactive 10-role color pickers.
- **Window Frame (labwc)**: Searchable gallery of labwc/Openbox themes rendered with actual `themerc` colors, corner radius slider, drop shadows toggle, and live `labwc --reconfigure`.
- **GTK Sync**: Keeps `~/.config/gtk-3.0/settings.ini`, `~/.gtkrc-2.0`, and `gsettings` aligned with your LXQt theme, icons, cursor, and font.
- **Icons & Cursors**: Searchable icon themes with real rendered icon strips, and searchable cursor themes with pure-Python Xcursor binary previews + cursor size slider synced across LXQt, GTK, and `~/.icons/default/index.theme`.
- **Fonts**: System UI font (Qt + GTK) with live specimen plus labwc titlebar, menu, and OSD font pickers.
- **Login Screen (LightDM)**: Live LightDM greeter mockup, searchable wallpaper gallery, image file browser, and solid color picker; copies home-folder images into `/usr/share/backgrounds/` (`0644`) and updates `/etc/lightdm/lightdm-gtk-greeter.conf` via `pkexec`.

## Requirements

- Python 3.10+
- PyGObject with GTK 4 (`python3-gi`, `gir1.2-gtk-4.0`, `python3-cairo`)
- LXQt + `labwc`

## Install

```sh
./install.sh
```

Launch via `lxqt-appearance` or **Preferences → LXQt Appearance (Custom)** in the application menu.

To uninstall:

```sh
./install.sh --uninstall
```
