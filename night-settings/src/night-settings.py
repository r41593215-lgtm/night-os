#!/usr/bin/env python3
# Night Settings - GUI control center for Night OS (Niri + system + pets)
# GTK4 + libadwaita. Applies changes to niri config, waybar, gtk, pets, bootloader.
import gi, os, json, subprocess, shutil, re
from pathlib import Path

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib

HOME = Path.home()
CFG = HOME / ".config/night-os"
CFG.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = CFG / "settings.json"
PETS_FILE = CFG / "pets.json"
NIRI_CFG = HOME / ".config/niri/config.kdl"
WAYBAR_CFG = HOME / ".config/waybar/style.css"
ALACRITTY_CFG = HOME / ".config/alacritty/alacritty.toml"
STARSHIP_CFG = HOME / ".config/starship.toml"
AUTOSTART = HOME / ".config/autostart"

DEFAULTS = {
    "theme": "dark",
    "accent": "#7aa2f7",
    "wallpaper": "/usr/share/backgrounds/night-os/default.jpg",
    "gaps": 10,
    "corner_radius": 14,
    "border_width": 2,
    "focus_color": "#7aa2f7",
    "inactive_color": "#414868",
    "opacity_active": 0.97,
    "opacity_inactive": 0.90,
    "blur": True,
    "animations": True,
    "clock_format": "24h",
    "font": "Inter 11",
    "mono_font": "JetBrainsMono Nerd Font 11",
    "cursor_theme": "Bibata-Modern-Ice",
    "cursor_size": 24,
    "touchpad_tap": True,
    "touchpad_natural": True,
    "night_light": False,
    "night_light_temp": 4500,
    "kb_layout": "us,ru",
    "kb_options": "grp:alt_shift_toggle",
    "autostart_pets": True,
    "autostart_welcome": False,
    "bootloader_style": "liquid-glass",
    "bootloader_pets": {"luna": True, "cat": True, "goose": True},
    "pet_speed": 1.0,
    "pet_scale": 1.0,
}

def load(path, defaults):
    if path.exists():
        try:
            d = defaults.copy(); d.update(json.loads(path.read_text())); return d
        except Exception:
            pass
    return defaults.copy()

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))

def run(cmd):
    return subprocess.run(cmd, shell=True, text=True, capture_output=True)

def notify(title, body):
    run(f"notify-send {json.dumps(title)} {json.dumps(body)}")

def ensure_autostart(name, exec_cmd, enabled):
    AUTOSTART.mkdir(parents=True, exist_ok=True)
    f = AUTOSTART / f"{name}.desktop"
    if enabled:
        f.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_cmd}\nX-GNOME-Autostart-enabled=true\n")
    elif f.exists():
        f.unlink()


class SettingsWin(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Night Settings")
        self.set_default_size(1080, 760)
        self.cfg = load(SETTINGS_FILE, DEFAULTS)
        self.pets_cfg = load(PETS_FILE, {"luna": {"enabled": True, "color": "#c4a7e7", "size": 1.0, "speed": 1.0},
                                         "cat": {"enabled": True, "fur": "#89b4fa", "eyes": "#a6e3a1", "size": 1.0, "speed": 1.0},
                                         "goose": {"enabled": True, "size": 1.0, "speed": 0.9}})
        self.build()

    def build(self):
        root = Adw.NavigationSplitView()
        root.set_sidebar_width_fraction(0.25)
        self.set_content(root)

        # sidebar
        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sidebar_box.append(Adw.HeaderBar())
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_UP_DOWN)

        sections = [
            ("appearance", "Внешний вид", "preferences-desktop-theme-symbolic"),
            ("niri", "Niri / Окна", "view-grid-symbolic"),
            ("input", "Ввод", "input-keyboard-symbolic"),
            ("display", "Дисплей", "video-display-symbolic"),
            ("pets", "Питомцы", "emblem-favorite-symbolic"),
            ("bootloader", "Загрузчик", "computer-symbolic"),
            ("apps", "Приложения", "system-software-install-symbolic"),
            ("about", "О системе", "help-about-symbolic"),
        ]
        listbox = Gtk.ListBox()
        listbox.add_css_class("navigation-sidebar")
        listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        for i, (sid, label, icon) in enumerate(sections):
            row = Gtk.ListBoxRow()
            b = Gtk.Box(spacing=10, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
            b.append(Gtk.Image.new_from_icon_name(icon))
            b.append(Gtk.Label(label=label, xalign=0))
            row.set_name(sid)
            row.set_child(b)
            listbox.append(row)
        listbox.connect("row-selected", self.on_nav)
        sc = Gtk.ScrolledWindow(vexpand=True); sc.set_child(listbox)
        sidebar_box.append(sc)
        root.set_sidebar(Adw.NavigationPage.new(sidebar_box, "Night Settings"))

        # content
        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        apply_btn = Gtk.Button(label="Применить")
        apply_btn.add_css_class("suggested-action")
        apply_btn.connect("clicked", self.apply_all)
        header.pack_end(apply_btn)
        content_box.append(header)

        sc2 = Gtk.ScrolledWindow(vexpand=True); sc2.set_child(self.stack)
        content_box.append(sc2)
        root.set_content(Adw.NavigationPage.new(content_box, "Настройки"))

        self.stack.add_named(self.page_appearance(), "appearance")
        self.stack.add_named(self.page_niri(), "niri")
        self.stack.add_named(self.page_input(), "input")
        self.stack.add_named(self.page_display(), "display")
        self.stack.add_named(self.page_pets(), "pets")
        self.stack.add_named(self.page_bootloader(), "bootloader")
        self.stack.add_named(self.page_apps(), "apps")
        self.stack.add_named(self.page_about(), "about")
        listbox.select_row(listbox.get_row_at_index(0))

    def on_nav(self, lb, row):
        if row:
            self.stack.set_visible_child_name(row.get_name())

    def page_wrap(self, title, desc):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                      margin_top=24, margin_bottom=24, margin_start=28, margin_end=28)
        t = Gtk.Label(label=title); t.add_css_class("title-1"); t.set_halign(Gtk.Align.START)
        d = Gtk.Label(label=desc); d.add_css_class("dim-label"); d.set_halign(Gtk.Align.START); d.set_wrap(True)
        box.append(t); box.append(d)
        return box

    def pref_group(self, box, title):
        g = Adw.PreferencesGroup()
        g.set_title(title)
        box.append(g)
        return g

    def switch_row(self, group, title, subtitle, key):
        row = Adw.ActionRow(); row.set_title(title); row.set_subtitle(subtitle)
        sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(self.cfg.get(key)))
        sw.connect("state-set", lambda _s, state, k=key: self.cfg.__setitem__(k, bool(state)))
        row.add_suffix(sw); row.set_activatable_widget(sw); group.add_row(row)
        return sw

    def spin_row(self, group, title, subtitle, key, low, high, step):
        row = Adw.ActionRow(); row.set_title(title); row.set_subtitle(subtitle)
        adj = Gtk.Adjustment(value=float(self.cfg.get(key, low)), lower=low, upper=high, step_increment=step, page_increment=step*5)
        spin = Gtk.SpinButton(adjustment=adj, digits=2 if step < 1 else 0, valign=Gtk.Align.CENTER)
        spin.connect("value-changed", lambda s, k=key: self.cfg.__setitem__(k, s.get_value()))
        row.add_suffix(spin); group.add_row(row)
        return spin

    def entry_row(self, group, title, subtitle, key):
        row = Adw.ActionRow(); row.set_title(title); row.set_subtitle(subtitle)
        entry = Gtk.Entry(text=str(self.cfg.get(key, "")), valign=Gtk.Align.CENTER, width_chars=24)
        entry.connect("changed", lambda e, k=key: self.cfg.__setitem__(k, e.get_text().strip()))
        row.add_suffix(entry); group.add_row(row)
        return entry

    def combo_row(self, group, title, subtitle, key, options):
        row = Adw.ActionRow(); row.set_title(title); row.set_subtitle(subtitle)
        combo = Gtk.ComboBoxText(valign=Gtk.Align.CENTER)
        for val, label in options:
            combo.append(val, label)
        combo.set_active_id(str(self.cfg.get(key, options[0][0])))
        combo.connect("changed", lambda c, k=key: self.cfg.__setitem__(k, c.get_active_id()))
        row.add_suffix(combo); group.add_row(row)
        return combo

    # --- pages ---
    def page_appearance(self):
        box = self.page_wrap("Внешний вид", "Тема, шрифты, курсор, обои — как в KDE Plasma, но для Night OS.")
        g = self.pref_group(box, "Тема")
        self.combo_row(g, "Режим темы", "Тёмная/светлая", "theme", [("dark","Тёмная"),("light","Светлая")])
        self.entry_row(g, "Акцентный цвет", "HEX, применяется к Niri/Waybar", "accent")
        self.entry_row(g, "Обои", "Путь к изображению", "wallpaper")

        g2 = self.pref_group(box, "Шрифты и курсор")
        self.entry_row(g2, "Интерфейсный шрифт", "GTK/Waybar", "font")
        self.entry_row(g2, "Моношрифт", "Терминал/код", "mono_font")
        self.entry_row(g2, "Тема курсора", "Имя темы курсора", "cursor_theme")
        self.spin_row(g2, "Размер курсора", "px", "cursor_size", 16, 64, 1)

        g3 = self.pref_group(box, "Быстрые действия")
        row = Adw.ActionRow(); row.set_title("Открыть GTK настройки"); row.set_subtitle("nwg-look / gtk темы")
        btn = Gtk.Button(label="Открыть", valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda _: run("nwg-look &"))
        row.add_suffix(btn); g3.add_row(row)
        return box

    def page_niri(self):
        box = self.page_wrap("Niri / Окна", "Гапы, рамки, углы, прозрачность, анимации — конфиг Niri.")
        g = self.pref_group(box, "Раскладка и окна")
        self.spin_row(g, "Gaps (отступы)", "Пиксели между окнами", "gaps", 0, 40, 1)
        self.spin_row(g, "Радиус углов", "Скругление рамки", "corner_radius", 0, 32, 1)
        self.spin_row(g, "Ширина рамки", "Пиксели", "border_width", 0, 8, 1)
        self.entry_row(g, "Цвет активной рамки", "HEX", "focus_color")
        self.entry_row(g, "Цвет неактивной рамки", "HEX", "inactive_color")

        g2 = self.pref_group(box, "Эффекты")
        self.spin_row(g2, "Прозрачность активного окна", "0.5 - 1.0", "opacity_active", 0.5, 1.0, 0.01)
        self.spin_row(g2, "Прозрачность неактивного", "0.5 - 1.0", "opacity_inactive", 0.5, 1.0, 0.01)
        self.switch_row(g2, "Анимации", "Плавные переходы Niri", "animations")

        g3 = self.pref_group(box, "Конфиг")
        row = Adw.ActionRow(); row.set_title("Открыть config.kdl"); row.set_subtitle(str(NIRI_CFG))
        btn = Gtk.Button(label="Открыть", valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda _: run(f"xdg-open '{NIRI_CFG}' &"))
        row.add_suffix(btn); g3.add_row(row)

        row2 = Adw.ActionRow(); row2.set_title("Перезагрузить Niri"); row2.set_subtitle("Применить layout/конфиг на лету")
        btn2 = Gtk.Button(label="Reload", valign=Gtk.Align.CENTER)
        btn2.connect("clicked", lambda _: run("niri msg action load-config-file"))
        row2.add_suffix(btn2); g3.add_row(row2)
        return box

    def page_input(self):
        box = self.page_wrap("Ввод", "Клавиатура, тачпад, раскладки.")
        g = self.pref_group(box, "Клавиатура")
        self.entry_row(g, "Раскладки", "Через запятую, например us,ru", "kb_layout")
        self.entry_row(g, "Опции XKB", "Например grp:alt_shift_toggle", "kb_options")
        g2 = self.pref_group(box, "Тачпад")
        self.switch_row(g2, "Tap-to-click", "Клик по тапу", "touchpad_tap")
        self.switch_row(g2, "Natural scroll", "Естественная прокрутка", "touchpad_natural")
        return box

    def page_display(self):
        box = self.page_wrap("Дисплей", "Ночная подсветка, масштаб, энергосбережение.")
        g = self.pref_group(box, "Ночная подсветка")
        self.switch_row(g, "Night Light", "Тёплый цвет экрана (gammastep)", "night_light")
        self.spin_row(g, "Температура", "K", "night_light_temp", 2500, 6500, 100)
        g2 = self.pref_group(box, "Энергия")
        row = Adw.ActionRow(); row.set_title("Питание / яркость"); row.set_subtitle("Открыть настройки питания")
        btn = Gtk.Button(label="Открыть", valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda _: run("xfce4-power-manager-settings & disown || gnome-control-center power & disown"))
        row.add_suffix(btn); g2.add_row(row)
        return box

    def page_pets(self):
        box = self.page_wrap("Питомцы", "Luna, кот, гусь — ходят по рабочему столу. Отдельные настройки для каждого.")
        g = self.pref_group(box, "Общие")
        self.switch_row(g, "Запускать питомцев при входе", "autostart night-pets", "autostart_pets")
        self.spin_row(g, "Глобальная скорость", "множитель", "pet_speed", 0.3, 3.0, 0.1)
        self.spin_row(g, "Глобальный размер", "множитель", "pet_scale", 0.5, 2.5, 0.1)

        # per-pet
        for pid, name, fields in [
            ("luna", "🌙 Luna (луна с ручками и ножками)", [("enabled","Включена", "bool"), ("color","Цвет", "color"), ("size","Размер", "float"), ("speed","Скорость","float")]),
            ("cat", "🐱 Кот", [("enabled","Включён","bool"), ("fur","Цвет шерсти","color"), ("eyes","Цвет глаз","color"), ("size","Размер","float"), ("speed","Скорость","float")]),
            ("goose", "🪿 Гусь", [("enabled","Включён","bool"), ("size","Размер","float"), ("speed","Скорость","float")]),
        ]:
            gp = self.pref_group(box, name)
            pcfg = self.pets_cfg.setdefault(pid, {})
            for key, label, kind in fields:
                if kind == "bool":
                    row = Adw.ActionRow(); row.set_title(label)
                    sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(pcfg.get(key, True)))
                    sw.connect("state-set", lambda _s, state, p=pid, k=key: self.pets_cfg.setdefault(p, {}).__setitem__(k, bool(state)))
                    row.add_suffix(sw); row.set_activatable_widget(sw); gp.add_row(row)
                elif kind == "color":
                    row = Adw.ActionRow(); row.set_title(label)
                    entry = Gtk.Entry(text=str(pcfg.get(key, "#ffffff")), valign=Gtk.Align.CENTER, width_chars=10)
                    entry.connect("changed", lambda e, p=pid, k=key: self.pets_cfg.setdefault(p, {}).__setitem__(k, e.get_text().strip()))
                    row.add_suffix(entry); gp.add_row(row)
                elif kind == "float":
                    row = Adw.ActionRow(); row.set_title(label)
                    adj = Gtk.Adjustment(value=float(pcfg.get(key, 1.0)), lower=0.3, upper=3.0, step_increment=0.1)
                    spin = Gtk.SpinButton(adjustment=adj, digits=1, valign=Gtk.Align.CENTER)
                    spin.connect("value-changed", lambda s, p=pid, k=key: self.pets_cfg.setdefault(p, {}).__setitem__(k, s.get_value()))
                    row.add_suffix(spin); gp.add_row(row)

        g3 = self.pref_group(box, "Управление")
        row = Adw.ActionRow(); row.set_title("Перезапустить питомцев"); row.set_subtitle("Применить изменения немедленно")
        btn = Gtk.Button(label="Перезапустить", valign=Gtk.Align.CENTER)
        btn.connect("clicked", self.restart_pets)
        row.add_suffix(btn); g3.add_row(row)
        return box

    def page_bootloader(self):
        box = self.page_wrap("Загрузчик", "Тема GRUB, стиль liquid-glass, питомцы в загрузчике, os-prober.")
        g = self.pref_group(box, "Стиль")
        self.combo_row(g, "Тема загрузчика", "Визуал GRUB", "bootloader_style",
                       [("liquid-glass","Liquid Glass (жидкое стекло)"), ("minimal","Minimal Dark"), ("classic","Classic Night")])
        g2 = self.pref_group(box, "Питомцы в загрузчике")
        g2.set_description("Питомцы рисуются на фоне GRUB-темы. Можно включить по отдельности или вместе.")
        for pid, name in [("luna","🌙 Luna"), ("cat","🐱 Кот"), ("goose","🪿 Гусь")]:
            row = Adw.ActionRow(); row.set_title(name)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(self.cfg.get("bootloader_pets", {}).get(pid, True)))
            sw.connect("state-set", lambda _s, state, p=pid: self.cfg.setdefault("bootloader_pets", {}).__setitem__(p, bool(state)))
            row.add_suffix(sw); row.set_activatable_widget(sw); g2.add_row(row)

        g3 = self.pref_group(box, "Система")
        row = Adw.ActionRow(); row.set_title("Применить тему GRUB"); row.set_subtitle("Требует root (pkexec). Пересоберёт grub.cfg")
        btn = Gtk.Button(label="Применить", valign=Gtk.Align.CENTER)
        btn.add_css_class("suggested-action")
        btn.connect("clicked", self.apply_bootloader)
        row.add_suffix(btn); g3.add_row(row)

        row2 = Adw.ActionRow(); row2.set_title("Обнаружение других ОС"); row2.set_subtitle("os-prober для Windows/Linux (включён по умолчанию)")
        btn2 = Gtk.Button(label="Сканировать", valign=Gtk.Align.CENTER)
        btn2.connect("clicked", lambda _: self.run_and_notify("pkexec os-prober", "os-prober"))
        row2.add_suffix(btn2); g3.add_row(row2)
        return box

    def page_apps(self):
        box = self.page_wrap("Приложения", "Быстрый доступ к Night Store и компонентам.")
        g = self.pref_group(box, "Night Store")
        row = Adw.ActionRow(); row.set_title("Открыть Night Store"); row.set_subtitle("pacman, Flatpak, AUR, пользовательские пакеты")
        btn = Gtk.Button(label="Открыть", valign=Gtk.Align.CENTER)
        btn.add_css_class("suggested-action")
        btn.connect("clicked", lambda _: run("night-store & disown"))
        row.add_suffix(btn); g.add_row(row)

        g2 = self.pref_group(box, "Компоненты")
        for name, desc, cmd in [
            ("Flatpak", "Поддержка Flatpak + Flathub", "pkexec sh -c 'pacman -S --needed --noconfirm flatpak && flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo'"),
            ("yay (AUR)", "AUR helper yay", "pkexec pacman -S --needed --noconfirm git base-devel && cd /tmp && git clone https://aur.archlinux.org/yay-bin.git && cd yay-bin && makepkg -si --noconfirm"),
            ("NVIDIA drivers", "nvidia + nvidia-utils", "pkexec pacman -S --needed --noconfirm nvidia nvidia-utils nvidia-settings"),
            ("Gaming (Steam/Wine)", "Steam, Lutris, Wine, Gamemode", "pkexec pacman -S --needed --noconfirm steam lutris wine-staging gamemode lib32-gamemode mangohud"),
            ("Roblox (Sober)", "Roblox через Sober (Flatpak)", "flatpak install -y flathub org.vinegarhq.Sober"),
        ]:
            row = Adw.ActionRow(); row.set_title(name); row.set_subtitle(desc)
            b = Gtk.Button(label="Установить", valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda _b, c=cmd, n=name: self.run_and_notify(c, n))
            row.add_suffix(b); g2.add_row(row)
        return box

    def page_about(self):
        box = self.page_wrap("О системе", "Night OS — Arch-based, твой.")
        g = self.pref_group(box, "Система")
        info = [
            ("ОС", "Night OS (Arch Linux)"),
            ("Сессии", "Niri (Wayland) / KDE Plasma 6"),
            ("Установщик", "nightos-installer (GTK4/libadwaita)"),
            ("Магазин", "Night Store (pacman + flatpak + AUR)"),
            ("Загрузчик", "GRUB2, liquid-glass theme, os-prober"),
            ("Питомцы", "Luna 🌙, Кот 🐱, Гусь 🪿"),
        ]
        for k, v in info:
            row = Adw.ActionRow(); row.set_title(k); row.set_subtitle(v); g.add_row(row)

        g2 = self.pref_group(box, "Быстрые ссылки")
        for name, cmd in [("Fastfetch", "alacritty -e fastfetch"), ("Обновить систему", "alacritty -e sudo pacman -Syu")]:
            row = Adw.ActionRow(); row.set_title(name)
            b = Gtk.Button(label="Запустить", valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda _b, c=cmd: run(c+" & disown"))
            row.add_suffix(b); g2.add_row(row)
        return box

    # --- actions ---
    def run_and_notify(self, cmd, name):
        def work():
            r = run(cmd)
            GLib.idle_add(notify, "Night Settings", f"{name}: {'готово' if r.returncode == 0 else 'ошибка'}")
        import threading; threading.Thread(target=work, daemon=True).start()
        notify("Night Settings", f"{name}: выполняется...")

    def restart_pets(self, *_):
        save(PETS_FILE, self.pets_cfg)
        run("pkill -f night-pets.py || true")
        run("python3 /usr/share/night-os/night-pets.py & disown")
        notify("Night Settings", "Питомцы перезапущены")

    def apply_bootloader(self, *_):
        save(SETTINGS_FILE, self.cfg)
        style = self.cfg.get("bootloader_style", "liquid-glass")
        pets = self.cfg.get("bootloader_pets", {})
        cmd = f"pkexec /usr/local/bin/night-apply-grub-theme {style} {'1' if pets.get('luna') else '0'} {'1' if pets.get('cat') else '0'} {'1' if pets.get('goose') else '0'}"
        self.run_and_notify(cmd, "GRUB theme")

    def apply_all(self, *_):
        save(SETTINGS_FILE, self.cfg)
        save(PETS_FILE, self.pets_cfg)
        ensure_autostart("night-pets", "python3 /usr/share/night-os/night-pets.py", self.cfg.get("autostart_pets", True))
        ensure_autostart("night-welcome", "python3 /usr/share/night-os/night-welcome.py", self.cfg.get("autostart_welcome", False))
        self.apply_niri()
        self.apply_gtk()
        self.apply_alacritty()
        self.apply_night_light()
        notify("Night Settings", "Настройки применены")

    def apply_niri(self):
        if not NIRI_CFG.exists():
            return
        text = NIRI_CFG.read_text()
        def rep(pattern, replacement, s, count=0):
            new, n = re.subn(pattern, replacement, s, count=count, flags=re.MULTILINE)
            return new if n else s
        gaps = int(self.cfg.get("gaps", 10))
        text = rep(r"gaps \d+", f"gaps {gaps}", text)
        bw = int(self.cfg.get("border_width", 2))
        # only replace width inside the border block (first occurrence)
        text = rep(r"(border\s*\{[^}]*?width\s+)\d+", rf"\g<1>{bw}", text, count=1)
        radius = float(self.cfg.get("corner_radius", 14))
        text = rep(r"geometry-corner-radius [0-9.]+", f"geometry-corner-radius {radius}", text)
        focus = self.cfg.get("focus_color", "#7aa2f7")
        inactive = self.cfg.get("inactive_color", "#414868")
        text = rep(r'active-color "#[0-9a-fA-F]+"', f'active-color "{focus}"', text)
        text = rep(r'inactive-color "#[0-9a-fA-F]+"', f'inactive-color "{inactive}"', text)
        layout = self.cfg.get("kb_layout", "us,ru")
        opts = self.cfg.get("kb_options", "grp:alt_shift_toggle")
        text = rep(r'layout "[^"]+"', f'layout "{layout}"', text)
        text = rep(r'options "[^"]+"', f'options "{opts}"', text)
        # toggle focus ring / border
        if not self.cfg.get("focus_ring", True):
            text = rep(r"(focus-ring\s*\{[^}]*?)(off)?\s*\n", lambda m: m.group(1)+"off\n" if "off" not in m.group(0) else m.group(0), text, count=1)
        else:
            text = rep(r"(focus-ring\s*\{)\s*off", r"\1", text, count=1)
        if not self.cfg.get("border", True):
            text = rep(r"(border\s*\{[^}]*?)(\s*off)?\s*(\n\s*width)", r"\1\n        off\3", text, count=1)
        NIRI_CFG.write_text(text)
        run("niri msg action load-config-file")

    def apply_gtk(self):
        mode = "prefer-dark" if self.cfg.get("theme") == "dark" else "prefer-light"
        for v in ["gtk-3.0", "gtk-4.0"]:
            p = HOME / f".config/{v}/settings.ini"
            p.parent.mkdir(parents=True, exist_ok=True)
            t = p.read_text() if p.exists() else "[Settings]\n"
            if "gtk-application-prefer-dark-theme" in t:
                t = re.sub(r"gtk-application-prefer-dark-theme=.*", f"gtk-application-prefer-dark-theme={'true' if mode=='prefer-dark' else 'false'}", t)
            else:
                t += f"\ngtk-application-prefer-dark-theme={'true' if mode=='prefer-dark' else 'false'}\n"
            if "gtk-font-name" in t:
                t = re.sub(r"gtk-font-name=.*", f"gtk-font-name={self.cfg.get('font','Inter 11')}", t)
            else:
                t += f"\ngtk-font-name={self.cfg.get('font','Inter 11')}\n"
            if "gtk-cursor-theme-name" in t:
                t = re.sub(r"gtk-cursor-theme-name=.*", f"gtk-cursor-theme-name={self.cfg.get('cursor_theme','Bibata-Modern-Ice')}", t)
            p.write_text(t)
        run(f"gsettings set org.gnome.desktop.interface color-scheme '{mode}' 2>/dev/null || true")

    def apply_alacritty(self):
        if not ALACRITTY_CFG.exists():
            return
        t = ALACRITTY_CFG.read_text()
        font = self.cfg.get("mono_font", "JetBrainsMono Nerd Font 11")
        family = font.rsplit(" ", 1)[0] if " " in font else font
        size = font.rsplit(" ", 1)[1] if " " in font and font.rsplit(" ", 1)[1].replace('.','',1).isdigit() else "11"
        t = re.sub(r'family = "[^"]+"', f'family = "{family}"', t, count=1)
        t = re.sub(r'size = [0-9.]+', f'size = {size}', t, count=1)
        ALACRITTY_CFG.write_text(t)

    def apply_night_light(self):
        if self.cfg.get("night_light"):
            temp = int(self.cfg.get("night_light_temp", 4500))
            run("pkill gammastep || true")
            run(f"gammastep -O {temp} & disown")
        else:
            run("pkill gammastep || true")


class SettingsApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.nightos.Settings")
    def do_activate(self, *a):
        SettingsWin(self).present()

if __name__ == "__main__":
    SettingsApp().run(None)
