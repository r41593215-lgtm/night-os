#!/usr/bin/env python3
"""Night Store - unified package manager GUI for Night OS.
Backends: pacman (official), flatpak (flathub), yay (AUR), local/user pkg.
"""
import gi, subprocess, threading, json, os, re, shlex
from pathlib import Path
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Gio, Pango

APP_ID = "io.nightos.Store"

def run(cmd, check=False):
    r = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip() or f"cmd failed: {cmd}")
    return r

def has(cmd): return shutil.which(cmd) is not None
import shutil

class Pkg:
    def __init__(self, name, source, desc="", version="", installed=False, app_id=""):
        self.name = name
        self.source = source  # pacman|flatpak|aur|local
        self.desc = desc
        self.version = version
        self.installed = installed
        self.app_id = app_id or name  # flatpak app id
        self.key = f"{source}:{self.app_id}"

class Backend:
    name = "base"
    def available(self): return True
    def search(self, query): return []
    def installed(self): return []
    def install(self, pkg): raise NotImplementedError
    def remove(self, pkg): raise NotImplementedError
    def update_all(self): raise NotImplementedError

class PacmanBackend(Backend):
    name = "pacman"
    def search(self, query):
        if not query: return []
        r = run(f"pacman -Ss {shlex.quote(query)} 2>/dev/null | head -80")
        pkgs = []
        lines = r.stdout.splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r'^(\S+)/(\S+)\s+(\S+)(.*)$', lines[i])
            if m:
                repo, name, ver, flags = m.groups()
                desc = lines[i+1].strip() if i+1 < len(lines) and not lines[i+1].startswith(" ") == False and not re.match(r'^\S+/', lines[i+1]) else ""
                # desc is next line indented
                if i+1 < len(lines) and lines[i+1].startswith("    "):
                    desc = lines[i+1].strip(); i += 2
                else:
                    i += 1
                inst = "[installed" in flags
                pkgs.append(Pkg(name, "pacman", desc, ver, inst))
            else:
                i += 1
        return pkgs
    def installed(self):
        r = run("pacman -Qe 2>/dev/null | head -200")
        out = []
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                out.append(Pkg(parts[0], "pacman", version=parts[1], installed=True))
        return out
    def install(self, pkg): return run(f"pkexec pacman -S --noconfirm {shlex.quote(pkg.name)}")
    def remove(self, pkg): return run(f"pkexec pacman -Rns --noconfirm {shlex.quote(pkg.name)}")
    def update_all(self): return run("pkexec pacman -Syu --noconfirm")

class FlatpakBackend(Backend):
    name = "flatpak"
    def available(self): return has("flatpak")
    def search(self, query):
        if not query or not self.available(): return []
        r = run(f"flatpak search --columns=application,name,description,version {shlex.quote(query)} 2>/dev/null | head -60")
        pkgs = []
        for line in r.stdout.splitlines():
            cols = [c.strip() for c in line.split('\t')]
            if len(cols) >= 3 and cols[0] and not cols[0].lower().startswith("application"):
                app_id, name, desc = cols[0], cols[1], cols[2]
                ver = cols[3] if len(cols) > 3 else ""
                pkgs.append(Pkg(name or app_id, "flatpak", desc, ver, False, app_id))
        return pkgs
    def installed(self):
        if not self.available(): return []
        r = run("flatpak list --app --columns=application,name,version 2>/dev/null")
        out = []
        for line in r.stdout.splitlines():
            cols = [c.strip() for c in line.split('\t')]
            if len(cols) >= 2:
                out.append(Pkg(cols[1], "flatpak", version=cols[2] if len(cols)>2 else "", installed=True, app_id=cols[0]))
        return out
    def install(self, pkg): return run(f"flatpak install -y flathub {shlex.quote(pkg.app_id)}")
    def remove(self, pkg): return run(f"flatpak uninstall -y {shlex.quote(pkg.app_id)}")
    def update_all(self): return run("flatpak update -y")

class AurBackend(Backend):
    name = "aur"
    def available(self): return has("yay") or has("paru")
    def _helper(self): return "yay" if has("yay") else "paru"
    def search(self, query):
        if not query or not self.available(): return []
        h = self._helper()
        r = run(f"{h} -Ssa {shlex.quote(query)} 2>/dev/null | head -80")
        pkgs = []
        lines = r.stdout.splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r'^(\S+)/(\S+)\s+(\S+)(.*)$', lines[i])
            if m:
                repo, name, ver, flags = m.groups()
                desc = ""
                if i+1 < len(lines) and lines[i+1].startswith("    "):
                    desc = lines[i+1].strip(); i += 2
                else:
                    i += 1
                if repo == "aur" or h:
                    pkgs.append(Pkg(name, "aur", desc, ver, "[installed" in flags))
            else:
                i += 1
        # dedupe, prefer aur-labeled
        return pkgs[:40]
    def installed(self):
        if not self.available(): return []
        h = self._helper()
        r = run(f"{h} -Qm 2>/dev/null | head -200")
        out = []
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2: out.append(Pkg(parts[0], "aur", version=parts[1], installed=True))
        return out
    def install(self, pkg):
        h = self._helper()
        # AUR needs non-root; pkexec not right for makepkg. Run in terminal-friendly way.
        return run(f"{h} -S --noconfirm {shlex.quote(pkg.name)}")
    def remove(self, pkg): return run(f"pkexec pacman -Rns --noconfirm {shlex.quote(pkg.name)}")
    def update_all(self):
        h = self._helper()
        return run(f"{h} -Syu --noconfirm")

class LocalBackend(Backend):
    name = "local"
    def search(self, query): return []  # local files are added manually
    def installed(self): return []
    def install(self, pkg):
        path = pkg.app_id
        if path.endswith(".pkg.tar.zst") or path.endswith(".pkg.tar.xz"):
            return run(f"pkexec pacman -U --noconfirm {shlex.quote(path)}")
        if path.endswith(".flatpakref") or path.endswith(".flatpak"):
            return run(f"flatpak install -y {shlex.quote(path)}")
        return run(f"echo 'Unknown local package format: {path}' && exit 1", check=False)
    def remove(self, pkg): return run("echo 'Remove local package via its source backend' && exit 1", check=False)
    def update_all(self): return run("echo 'No update for local packages'")

BACKENDS = {b.name: b for b in [PacmanBackend(), FlatpakBackend(), AurBackend(), LocalBackend()]}

CURATED = [
    # name, source, desc, app_id(for flatpak)
    ("firefox", "pacman", "Быстрый и приватный браузер", "firefox"),
    ("chromium", "pacman", "Браузер Chromium", "chromium"),
    ("org.mozilla.firefox", "flatpak", "Firefox (Flatpak)", "org.mozilla.firefox"),
    ("libreoffice-fresh", "pacman", "Офисный пакет", "libreoffice-fresh"),
    ("vlc", "pacman", "Медиаплеер VLC", "vlc"),
    ("org.videolan.VLC", "flatpak", "VLC (Flatpak)", "org.videolan.VLC"),
    ("gimp", "pacman", "Редактор изображений", "gimp"),
    ("org.blender.Blender", "flatpak", "3D редактор Blender", "org.blender.Blender"),
    ("steam", "pacman", "Steam", "steam"),
    ("com.valvesoftware.Steam", "flatpak", "Steam (Flatpak)", "com.valvesoftware.Steam"),
    ("org.vinegarhq.Sober", "flatpak", "Roblox для Linux (Sober)", "org.vinegarhq.Sober"),
    ("com.discordapp.Discord", "flatpak", "Discord", "com.discordapp.Discord"),
    ("org.telegram.desktop", "flatpak", "Telegram Desktop", "org.telegram.desktop"),
    ("code", "pacman", "Visual Studio Code (OSS)", "code"),
    ("com.visualstudio.code", "flatpak", "VS Code (Flatpak)", "com.visualstudio.code"),
    ("obs-studio", "pacman", "OBS Studio", "obs-studio"),
    ("org.kde.kdenlive", "flatpak", "Kdenlive видеоредактор", "org.kde.kdenlive"),
    ("org.gnome.Calculator", "flatpak", "Калькулятор", "org.gnome.Calculator"),
    ("foot", "pacman", "Лёгкий Wayland терминал", "foot"),
    ("kitty", "pacman", "Терминал Kitty", "kitty"),
]

class StoreWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Night Store")
        self.set_default_size(1100, 720)
        self.backends = BACKENDS
        self.selected_source = "all"  # all|pacman|flatpak|aur|local|installed
        self.current_pkgs = []
        self.queue = []  # (action, pkg)
        self.build_ui()
        self.load_curated()

    def build_ui(self):
        # style
        provider = Gtk.CssProvider()
        provider.load_from_data(b"""
        window { background: #0f1117; }
        .sidebar { background: #141824; border-right: 1px solid #252a3a; }
        .pkg-card { background: #1a1f2e; border-radius: 12px; padding: 10px; margin: 4px; }
        .pkg-card:hover { background: #21283a; }
        .source-pill { font-size: 10px; padding: 2px 8px; border-radius: 999px; background: #2a3350; color: #9cc9ff; }
        .accent { color: #8ad7ff; }
        .title { font-size: 18px; font-weight: 700; }
        """)
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        toast_overlay = Adw.ToastOverlay()
        self.toast_overlay = toast_overlay
        self.set_content(toast_overlay)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        toast_overlay.set_child(root)

        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Night Store"))
        # search
        self.search_entry = Gtk.SearchEntry(placeholder_text="Поиск приложений, пакетов, flatpak, AUR...")
        self.search_entry.set_hexpand(True)
        self.search_entry.set_max_width_chars(60)
        self.search_entry.connect("activate", self.on_search)
        header.set_title_widget(self.search_entry)
        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Обновить списки")
        refresh_btn.connect("clicked", lambda *_: self.on_search(None))
        header.pack_end(refresh_btn)
        update_btn = Gtk.Button(label="Обновить всё")
        update_btn.connect("clicked", self.on_update_all)
        header.pack_end(update_btn)
        root.append(header)

        main = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        main.set_vexpand(True)
        root.append(main)

        # sidebar
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        side.add_css_class("sidebar")
        side.set_size_request(220, -1)
        side.set_margin_top(10); side.set_margin_bottom(10); side.set_margin_start(10); side.set_margin_end(6)
        main.append(side)

        side.append(Gtk.Label(label="Night Store", xalign=0, css_classes=["title"]))
        side.append(Gtk.Label(label="Пакеты, Flatpak, AUR, пользовательские", xalign=0, css_classes=["dim-label"]))
        side.append(Gtk.Separator(margin_top=8, margin_bottom=8))

        self.source_list = Gtk.ListBox()
        self.source_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.source_list.add_css_class("navigation-sidebar")
        for key, label, icon in [
            ("all", "Все источники", "view-grid-symbolic"),
            ("pacman", "Pacman (официальные)", "package-x-generic-symbolic"),
            ("flatpak", "Flatpak (Flathub)", "system-software-install-symbolic"),
            ("aur", "AUR (yay)", "utilities-terminal-symbolic"),
            ("local", "Локальные / пользовательские", "folder-symbolic"),
            ("installed", "Установленные", "emblem-ok-symbolic"),
        ]:
            row = Gtk.ListBoxRow()
            b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            b.set_margin_top(8); b.set_margin_bottom(8); b.set_margin_start(8); b.set_margin_end(8)
            b.append(Gtk.Image.new_from_icon_name(icon))
            b.append(Gtk.Label(label=label, xalign=0))
            row.set_child(b)
            row._key = key
            self.source_list.append(row)
        self.source_list.connect("row-selected", self.on_source_selected)
        self.source_list.select_row(self.source_list.get_row_at_index(0))
        side.append(self.source_list)

        side.append(Gtk.Separator(margin_top=8, margin_bottom=8))
        add_local = Gtk.Button(label="Установить локальный файл...")
        add_local.connect("clicked", self.on_add_local)
        side.append(add_local)

        self.queue_label = Gtk.Label(label="Очередь: пусто", xalign=0, css_classes=["dim-label"])
        self.queue_label.set_margin_top(12)
        side.append(self.queue_label)

        # content
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_hexpand(True); content.set_vexpand(True)
        content.set_margin_top(10); content.set_margin_bottom(10); content.set_margin_start(6); content.set_margin_end(10)
        main.append(content)

        self.status = Gtk.Label(label="Готово. Введите запрос или выберите категорию.", xalign=0)
        self.status.add_css_class("dim-label")
        content.append(self.status)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        content.append(scrolled)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.add_css_class("boxed-list")
        scrolled.set_child(self.listbox)

        # log
        self.log_buf = Gtk.TextBuffer()
        log_view = Gtk.TextView(buffer=self.log_buf)
        log_view.set_editable(False); log_view.set_monospace(True)
        log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        log_scroll = Gtk.ScrolledWindow(min_content_height=140)
        log_scroll.set_child(log_view)
        exp = Gtk.Expander(label="Журнал операций")
        exp.set_child(log_scroll)
        content.append(exp)

    def toast(self, msg):
        self.toast_overlay.add_toast(Adw.Toast.new(msg))

    def log(self, msg):
        GLib.idle_add(lambda: (self.log_buf.insert(self.log_buf.get_end_iter(), msg + "\n"), False)[-1])

    def set_status(self, msg):
        GLib.idle_add(lambda: self.status.set_text(msg))

    def clear_list(self):
        while True:
            row = self.listbox.get_row_at_index(0)
            if row is None: break
            self.listbox.remove(row)

    def add_pkg_row(self, pkg):
        row = Gtk.ListBoxRow()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.add_css_class("pkg-card")
        box.set_margin_top(4); box.set_margin_bottom(4); box.set_margin_start(4); box.set_margin_end(4)

        icon = Gtk.Image.new_from_icon_name("system-software-install-symbolic")
        icon.set_pixel_size(32)
        box.append(icon)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info.set_hexpand(True)
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=pkg.name, xalign=0)
        name_lbl.add_css_class("heading")
        name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_row.append(name_lbl)
        pill = Gtk.Label(label=pkg.source)
        pill.add_css_class("source-pill")
        name_row.append(pill)
        if pkg.installed:
            inst = Gtk.Label(label="установлено")
            inst.add_css_class("success")
            name_row.append(inst)
        info.append(name_row)
        desc = Gtk.Label(label=pkg.desc or pkg.app_id, xalign=0)
        desc.add_css_class("dim-label")
        desc.set_wrap(True); desc.set_ellipsize(Pango.EllipsizeMode.END); desc.set_lines(2)
        info.append(desc)
        ver = Gtk.Label(label=pkg.version, xalign=0)
        ver.add_css_class("dim-label")
        info.append(ver)
        box.append(info)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_box.set_valign(Gtk.Align.CENTER)
        if pkg.installed:
            btn = Gtk.Button(label="Удалить")
            btn.add_css_class("destructive-action")
            btn.connect("clicked", lambda *_: self.run_action("remove", pkg))
        else:
            btn = Gtk.Button(label="Установить")
            btn.add_css_class("suggested-action")
            btn.connect("clicked", lambda *_: self.run_action("install", pkg))
        btn_box.append(btn)
        box.append(btn_box)

        row.set_child(box)
        self.listbox.append(row)

    def render_pkgs(self, pkgs):
        self.clear_list()
        self.current_pkgs = pkgs
        for p in pkgs:
            self.add_pkg_row(p)
        self.set_status(f"Показано: {len(pkgs)}")

    def on_source_selected(self, listbox, row):
        if not row: return
        self.selected_source = row._key
        if row._key == "installed":
            self.load_installed()
        elif row._key == "all" and not self.search_entry.get_text().strip():
            self.load_curated()
        elif self.search_entry.get_text().strip():
            self.on_search(None)

    def load_curated(self):
        pkgs = []
        for name, source, desc, app_id in CURATED:
            if self.selected_source in ("all", source):
                pkgs.append(Pkg(name, source, desc, "", False, app_id))
        self.render_pkgs(pkgs)
        self.set_status("Подборка Night OS. Используйте поиск для pacman/flatpak/AUR.")

    def load_installed(self):
        self.set_status("Загрузка установленных пакетов...")
        def work():
            pkgs = []
            for name, b in self.backends.items():
                if name == "local": continue
                if self.selected_source not in ("all", "installed", name): continue
                try:
                    pkgs.extend(b.installed())
                except Exception as e:
                    self.log(f"[{name}] ошибка списка: {e}")
            # unique
            seen = set(); uniq = []
            for p in pkgs:
                if p.key in seen: continue
                seen.add(p.key); uniq.append(p)
            GLib.idle_add(self.render_pkgs, uniq[:300])
        threading.Thread(target=work, daemon=True).start()

    def on_search(self, _):
        q = self.search_entry.get_text().strip()
        if not q:
            self.load_curated(); return
        self.set_status(f"Поиск: {q} ...")
        source = self.selected_source
        def work():
            pkgs = []
            for name, b in self.backends.items():
                if name == "local": continue
                if source not in ("all", name, "installed"): continue
                if not b.available(): continue
                try:
                    pkgs.extend(b.search(q))
                except Exception as e:
                    self.log(f"[{name}] ошибка поиска: {e}")
            seen = set(); uniq = []
            for p in pkgs:
                if p.key in seen: continue
                seen.add(p.key); uniq.append(p)
            GLib.idle_add(self.render_pkgs, uniq[:120])
        threading.Thread(target=work, daemon=True).start()

    def on_add_local(self, _):
        dialog = Gtk.FileDialog()
        dialog.set_title("Выберите пакет")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        f = Gtk.FileFilter(); f.set_name("Пакеты")
        for pat in ["*.pkg.tar.zst", "*.pkg.tar.xz", "*.flatpakref", "*.flatpak", "*.AppImage"]:
            f.add_pattern(pat)
        filters.append(f)
        dialog.set_filters(filters)
        dialog.open(self, None, self._on_local_picked)

    def _on_local_picked(self, dialog, result):
        try:
            f = dialog.open_finish(result)
        except Exception:
            return
        path = f.get_path()
        name = os.path.basename(path)
        pkg = Pkg(name, "local", f"Локальный файл: {path}", "", False, path)
        self.run_action("install", pkg)

    def run_action(self, action, pkg):
        self.toast(f"{action}: {pkg.name}")
        self.log(f"$ {action} {pkg.source}:{pkg.app_id}")
        def work():
            try:
                b = self.backends.get(pkg.source)
                if not b:
                    self.log("Неизвестный backend"); return
                r = b.install(pkg) if action == "install" else b.remove(pkg)
                out = (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")
                self.log(out.strip()[-4000:] if out.strip() else "(ok)")
                self.log(f"[exit {r.returncode}]")
                GLib.idle_add(self.toast, f"Готово: {pkg.name}" if r.returncode == 0 else f"Ошибка: {pkg.name}")
            except Exception as e:
                self.log(f"Ошибка: {e}")
                GLib.idle_add(self.toast, f"Ошибка: {e}")
        threading.Thread(target=work, daemon=True).start()

    def on_update_all(self, _):
        source = self.selected_source
        self.toast("Обновление...")
        def work():
            for name, b in self.backends.items():
                if source not in ("all", name, "installed"): continue
                if name == "local" or not b.available(): continue
                self.log(f"== Обновление {name} ==")
                try:
                    r = b.update_all()
                    self.log(((r.stdout or "") + (r.stderr or ""))[-2000:])
                    self.log(f"[exit {r.returncode}]")
                except Exception as e:
                    self.log(f"Ошибка {name}: {e}")
            GLib.idle_add(self.toast, "Обновление завершено")
        threading.Thread(target=work, daemon=True).start()

class StoreApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
    def do_activate(self, *a):
        win = StoreWindow(self)
        win.present()

def main():
    app = StoreApp()
    app.run(None)

if __name__ == "__main__":
    main()

    def on_install_local(self, _):
        dialog = Gtk.FileDialog(title="Выберите пакет")
        f = Gtk.FileFilter(); f.set_name("Пакеты")
        for pat in ["*.pkg.tar.zst", "*.pkg.tar.xz", "*.flatpakref", "*.flatpak", "*.AppImage"]:
            f.add_pattern(pat)
        filters = Gio.ListStore.new(Gtk.FileFilter); filters.append(f)
        dialog.set_filters(filters); dialog.set_default_filter(f)
        dialog.open(self, None, self._on_local_picked)

    def _on_local_picked(self, dialog, res):
        try:
            f = dialog.open_finish(res)
        except Exception:
            return
        path = f.get_path()
        if not path: return
        if path.endswith(('.pkg.tar.zst', '.pkg.tar.xz')):
            cmd = f"pkexec pacman -U --noconfirm '{path}'"
        elif path.endswith('.flatpakref'):
            cmd = f"flatpak install -y --user '{path}'"
        elif path.endswith('.flatpak'):
            cmd = f"flatpak install -y --user '{path}'"
        elif path.endswith('.AppImage'):
            dest = Path.home() / '.local/bin' / Path(path).name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest); os.chmod(dest, 0o755)
            self.toast_overlay.add_toast(Adw.Toast(title=f"AppImage установлен: {dest}"))
            return
        else:
            self.toast_overlay.add_toast(Adw.Toast(title="Неизвестный формат"))
            return
        self._run_cmd(cmd, f"Установка {Path(path).name}")

    def run_action(self, action, pkg):
        if pkg.source == "pacman":
            cmd = f"pkexec pacman -S --noconfirm {shlex.quote(pkg.name)}" if action == "install" else f"pkexec pacman -Rns --noconfirm {shlex.quote(pkg.name)}"
        elif pkg.source == "flatpak":
            ref = pkg.app_id or pkg.name
            cmd = f"flatpak install -y flathub {shlex.quote(ref)}" if action == "install" else f"flatpak uninstall -y {shlex.quote(ref)}"
        elif pkg.source == "aur":
            helper = "yay" if shutil.which("yay") else ("paru" if shutil.which("paru") else None)
            if not helper:
                self.toast_overlay.add_toast(Adw.Toast(title="AUR helper (yay/paru) не найден"))
                return
            cmd = f"{helper} -S --noconfirm {shlex.quote(pkg.name)}" if action == "install" else f"{helper} -Rns --noconfirm {shlex.quote(pkg.name)}"
        else:
            return
        self._run_cmd(cmd, f"{action}: {pkg.name}")

    def _run_cmd(self, cmd, title):
        self.status.set_text(title + "...")
        self.progress.set_visible(True); self.progress.pulse()
        def work():
            # run in terminal for interactive sudo/pkexec if needed
            term = None
            for t in ["foot", "kitty", "alacritty", "konsole", "gnome-terminal", "xterm"]:
                if shutil.which(t):
                    term = t; break
            if term in ("foot","kitty","alacritty","xterm"):
                full = [term, "bash", "-lc", cmd + "; echo; echo '[Night Store] Готово. Enter для закрытия.'; read"]
            elif term == "konsole":
                full = ["konsole", "-e", "bash", "-lc", cmd + "; read -p Done"]
            elif term == "gnome-terminal":
                full = ["gnome-terminal", "--", "bash", "-lc", cmd + "; read -p Done"]
            else:
                full = ["bash","-lc", cmd]
            try:
                subprocess.run(full)
                GLib.idle_add(self.toast_overlay.add_toast, Adw.Toast(title=f"Готово: {title}"))
            except Exception as e:
                GLib.idle_add(self.toast_overlay.add_toast, Adw.Toast(title=f"Ошибка: {e}"))
            GLib.idle_add(self.status.set_text, "Готово")
            GLib.idle_add(self.progress.set_visible, False)
            GLib.idle_add(self.refresh_list)
        threading.Thread(target=work, daemon=True).start()


class StoreApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
    def do_activate(self, *a):
        StoreWindow(self).present()

if __name__ == "__main__":
    StoreApp().run(None)
