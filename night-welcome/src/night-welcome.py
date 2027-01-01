#!/usr/bin/env python3
"""Night Welcome - first-run setup for Night OS."""
import gi, os, json, subprocess
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gio

APP_ID = "io.nightos.Welcome"
CONFIG = os.path.expanduser("~/.config/night-os/config.json")
AUTOSTART = os.path.expanduser("~/.config/autostart/night-welcome.desktop")

def run(cmd):
    return subprocess.run(cmd, shell=True)

def load_config():
    try:
        with open(CONFIG) as f: return json.load(f)
    except Exception:
        return {"theme":"dark","accent":"violet","desktop":"niri","pets":{"luna":True,"cat":True,"goose":False}}

def save_config(cfg):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w") as f: json.dump(cfg, f, indent=2)

class WelcomeWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Welcome to Night OS")
        self.set_default_size(860, 640)
        self.cfg = load_config()
        self.build()

    def build(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        root.append(header)

        self.carousel = Adw.Carousel()
        self.carousel.set_vexpand(True)
        self.carousel.set_hexpand(True)
        root.append(self.carousel)

        dots = Adw.CarouselIndicatorDots()
        dots.set_carousel(self.carousel)
        root.append(dots)

        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        nav.set_margin_start(24); nav.set_margin_end(24); nav.set_margin_bottom(18)
        self.btn_back = Gtk.Button(label="Назад")
        self.btn_back.connect("clicked", lambda _: self.carousel.scroll_to(self.carousel.get_nth_page(max(0, int(self.carousel.get_position())-1)), True))
        self.btn_next = Gtk.Button(label="Далее")
        self.btn_next.add_css_class("suggested-action")
        self.btn_next.connect("clicked", self.on_next)
        nav.append(self.btn_back)
        spacer = Gtk.Box(); spacer.set_hexpand(True); nav.append(spacer)
        nav.append(self.btn_next)
        root.append(nav)

        self.carousel.append(self.page_welcome())
        self.carousel.append(self.page_theme())
        self.carousel.append(self.page_pets())
        self.carousel.append(self.page_apps())
        self.carousel.append(self.page_finish())

    def wrap(self, icon, title, subtitle):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER); box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(30); box.set_margin_bottom(30); box.set_margin_start(40); box.set_margin_end(40)
        img = Gtk.Image.new_from_icon_name(icon)
        img.set_pixel_size(96)
        t = Gtk.Label(label=title); t.add_css_class("title-1")
        s = Gtk.Label(label=subtitle); s.add_css_class("dim-label"); s.set_wrap(True); s.set_justify(Gtk.Justification.CENTER); s.set_max_width_chars(60)
        box.append(img); box.append(t); box.append(s)
        return box

    def page_welcome(self):
        box = self.wrap("weather-clear-night-symbolic", "Добро пожаловать в Night OS",
                        "Быстрая система на базе Arch Linux. Давайте настроим тему, питомцев и базовые приложения за минуту.")
        features = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        features.set_halign(Gtk.Align.CENTER)
        for icon, text in [
            ("preferences-desktop-display-symbolic", "KDE Plasma 6 и Niri - выбирайте оболочку при входе"),
            ("system-software-install-symbolic", "Night Store - pacman, Flatpak, AUR и пользовательские пакеты"),
            ("emblem-favorite-symbolic", "Живые питомцы на рабочем столе"),
        ]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.append(Gtk.Image.new_from_icon_name(icon))
            row.append(Gtk.Label(label=text))
            features.append(row)
        box.append(features)
        return box

    def page_theme(self):
        box = self.wrap("preferences-desktop-theme-symbolic", "Тема и акцент",
                        "Night OS использует тёмную тему по умолчанию. Можно переключить и выбрать акцент.")
        group = Adw.PreferencesGroup()
        group.set_maximum_size(600)

        row_dark = Adw.SwitchRow(title="Тёмная тема", subtitle="Night Liquid Glass (рекомендуется)")
        row_dark.set_active(self.cfg.get("theme","dark") == "dark")
        row_dark.connect("notify::active", lambda w, *_: self.set_theme("dark" if w.get_active() else "light"))
        group.add(row_dark)

        accent_row = Adw.ComboRow(title="Акцент", subtitle="Цвет подсветки интерфейса")
        accents = Gtk.StringList.new(["Violet (Night)", "Blue", "Cyan", "Green", "Rose"])
        accent_row.set_model(accents)
        accent_row.connect("notify::selected", lambda w, *_: self.set_accent(["violet","blue","cyan","green","rose"][w.get_selected()]))
        group.add(accent_row)

        wall_row = Adw.ActionRow(title="Обои Night OS", subtitle="Установить фирменные обои")
        btn = Gtk.Button(label="Применить"); btn.set_valign(Gtk.Align.CENTER)
        btn.connect("clicked", lambda _: run("night-apply-wallpaper default"))
        wall_row.add_suffix(btn)
        group.add(wall_row)
        box.append(group)
        return box

    def page_pets(self):
        box = self.wrap("face-smile-symbolic", "Питомцы рабочего стола",
                        "Луна, кот и гусь могут жить на рабочем столе. Кликайте по ним для команд: спать, сидеть, идти.")
        group = Adw.PreferencesGroup(); group.set_maximum_size(600)
        for key, title, sub in [
            ("luna", "Луна", "Лунный дух с ручками и ножками"),
            ("cat", "Кот", "Цвет кожи/шерсти и глаз настраивается"),
            ("goose", "Гусь", "Ходит и иногда щиплет курсор (безопасно)"),
        ]:
            row = Adw.SwitchRow(title=title, subtitle=sub)
            row.set_active(self.cfg.get("pets",{}).get(key, False))
            row.connect("notify::active", lambda w, _, k=key: self.toggle_pet(k, w.get_active()))
            group.add(row)

        tune = Adw.ActionRow(title="Настроить питомцев", subtitle="Цвета, размер, скорость, поведение")
        btn = Gtk.Button(label="Открыть"); btn.set_valign(Gtk.Align.CENTER)
        btn.connect("clicked", lambda _: run("night-pets-settings &"))
        tune.add_suffix(btn); tune.add_activatable_widget(btn)
        group.add(tune)
        box.append(group)
        return box

    def page_apps(self):
        box = self.wrap("system-software-install-symbolic", "Приложения и обновления",
                        "Night Store объединяет pacman, Flatpak, AUR и локальные пакеты.")
        group = Adw.PreferencesGroup(); group.set_maximum_size(600)

        upd = Adw.ActionRow(title="Обновить систему", subtitle="pacman -Syu + flatpak update")
        b1 = Gtk.Button(label="Обновить"); b1.set_valign(Gtk.Align.CENTER)
        b1.connect("clicked", lambda _: run("kitty -e bash -lc 'sudo pacman -Syu; flatpak update; echo; read -p \"Готово. Enter...\"' &"))
        upd.add_suffix(b1); group.add(upd)

        store = Adw.ActionRow(title="Открыть Night Store", subtitle="Установить приложения и компоненты")
        b2 = Gtk.Button(label="Открыть"); b2.set_valign(Gtk.Align.CENTER)
        b2.connect("clicked", lambda _: run("night-store &"))
        store.add_suffix(b2); group.add(store)

        flat = Adw.ActionRow(title="Включить Flatpak", subtitle="Flathub уже добавлен установщиком")
        b3 = Gtk.Button(label="Проверить"); b3.set_valign(Gtk.Align.CENTER)
        b3.connect("clicked", lambda _: run("kitty -e bash -lc 'flatpak remotes; read -p \"Enter...\"' &"))
        flat.add_suffix(b3); group.add(flat)
        box.append(group)
        return box

    def page_finish(self):
        box = self.wrap("emblem-ok-symbolic", "Готово",
                        "Night OS настроена. Вы всегда можете открыть это окно из меню или изменить параметры в Night Settings.")
        group = Adw.PreferencesGroup(); group.set_maximum_size(600)
        row = Adw.SwitchRow(title="Показывать при запуске", subtitle="Можно выключить после первого знакомства")
        row.set_active(not os.path.exists(os.path.expanduser("~/.config/night-os/welcome-done")))
        row.connect("notify::active", self.toggle_autostart)
        group.add(row)
        box.append(group)
        return box

    def on_next(self, _):
        pos = int(self.carousel.get_position())
        n = self.carousel.get_n_pages()
        if pos < n - 1:
            self.carousel.scroll_to(self.carousel.get_nth_page(pos+1), True)
        else:
            self.finish()

    def finish(self):
        os.makedirs(os.path.expanduser("~/.config/night-os"), exist_ok=True)
        with open(os.path.expanduser("~/.config/night-os/welcome-done"), "w") as f: f.write("ok\n")
        save_config(self.cfg)
        # apply pets
        pets = self.cfg.get("pets", {})
        if any(pets.values()):
            run("systemctl --user enable --now night-pets.service || true")
        else:
            run("systemctl --user disable --now night-pets.service || true")
        self.close()

    def toggle_autostart(self, w, *_):
        if w.get_active():
            try: os.remove(os.path.expanduser("~/.config/night-os/welcome-done"))
            except FileNotFoundError: pass
        else:
            os.makedirs(os.path.expanduser("~/.config/night-os"), exist_ok=True)
            with open(os.path.expanduser("~/.config/night-os/welcome-done"), "w") as f: f.write("ok\n")

    def set_theme(self, mode):
        self.cfg["theme"] = mode
        save_config(self.cfg)
        if mode == "dark":
            run("gsettings set org.gnome.desktop.interface color-scheme prefer-dark || true")
            run("plasma-apply-colorscheme BreezeDark 2>/dev/null || true")
        else:
            run("gsettings set org.gnome.desktop.interface color-scheme prefer-light || true")
            run("plasma-apply-colorscheme BreezeLight 2>/dev/null || true")

    def set_accent(self, accent):
        self.cfg["accent"] = accent
        save_config(self.cfg)

    def toggle_pet(self, key, val):
        self.cfg.setdefault("pets", {})[key] = val
        save_config(self.cfg)

class WelcomeApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
    def do_activate(self):
        win = WelcomeWindow(self)
        win.present()

if __name__ == "__main__":
    WelcomeApp().run(None)
