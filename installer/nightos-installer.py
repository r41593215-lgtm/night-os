#!/usr/bin/env python3
"""
Night OS Installer - GTK4/libadwaita GUI installer.
Stages: Welcome -> Network -> Disk -> User -> Desktop -> Apps/Components -> Summary -> Install.
Runs real Arch install commands when executed on the live ISO (root).
"""
import gi, os, sys, json, subprocess, threading, shutil, re
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, Pango

APP_ID = "io.nightos.Installer"

def sh(cmd, check=True, capture=True):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), text=True,
                       capture_output=capture, check=False)
    if check and r.returncode != 0:
        raise RuntimeError(f"cmd failed ({r.returncode}): {cmd}\n{r.stderr.strip()}")
    return r.stdout.strip() if capture else ""

def list_disks():
    out = sh("lsblk -J -b -o NAME,SIZE,TYPE,MODEL,TRAN,FSTYPE,MOUNTPOINT,LABEL")
    data = json.loads(out)
    disks = []
    for d in data.get("blockdevices", []):
        if d.get("type") == "disk":
            disks.append({
                "name": d["name"],
                "path": f"/dev/{d['name']}",
                "size": int(d.get("size", 0)),
                "model": (d.get("model") or "Disk").strip(),
                "tran": d.get("tran") or "",
                "children": d.get("children") or [],
            })
    return disks

def has_windows():
    # detect Windows partitions/bootloaders
    try:
        out = sh("lsblk -f -J")
        data = json.loads(out)
        hints = {"ntfs", "vfat"}
        labels = {"Windows", "EFI", "SYSTEM"}
        def walk(nodes):
            for n in nodes:
                fs = (n.get("fstype") or "").lower()
                label = (n.get("label") or "")
                if fs == "ntfs" or "microsoft" in label.lower() or "windows" in label.lower():
                    return True
                if walk(n.get("children") or []):
                    return True
            return False
        return walk(data.get("blockdevices", []))
    except Exception:
        return False

class InstallPlan:
    def __init__(self):
        self.locale = "ru_RU.UTF-8"
        self.timezone = "Europe/Moscow"
        self.keyboard = "us"
        self.hostname = "nightos"
        self.username = "night"
        self.password = ""
        self.root_password = ""
        self.autologin = True
        self.disk = ""            # /dev/sdX
        self.mode = "erase"       # erase | manual
        self.efi = True
        self.swap_gb = 4
        self.filesystem = "btrfs" # btrfs | ext4
        self.desktop = "both"     # kde | niri | both
        self.install_flatpak = True
        self.install_yay = True
        self.install_roblox = False
        self.install_opencode = True
        self.install_gaming = False
        self.install_office = True
        self.extra_apps = ["firefox", "kate", "mpv", "fastfetch"]
        self.pet_luna = True
        self.pet_cat = True
        self.pet_goose = False
        # manual partitioning
        self.manual_root = ""
        self.manual_efi = ""
        self.manual_swap = ""
        self.manual_format_root = True
        self.manual_format_efi = False
        self.bootloader_style = "liquid-glass"  # liquid-glass | minimal

    def summary(self):
        return f"""Locale: {self.locale}
Timezone: {self.timezone}
Keyboard: {self.keyboard}
Hostname: {self.hostname}
User: {self.username} (autologin={self.autologin})
Disk: {self.disk} mode={self.mode} fs={self.filesystem} efi={self.efi} swap={self.swap_gb}G
Desktop: {self.desktop}
Flatpak: {self.install_flatpak}  yay/AUR: {self.install_yay}
Roblox (Sober): {self.install_roblox}  OpenCode/Gambiarra: {self.install_opencode}
Gaming extras: {self.install_gaming}  Office: {self.install_office}
Pets: luna={self.pet_luna} cat={self.pet_cat} goose={self.pet_goose}
Bootloader style: {self.bootloader_style}
"""

class InstallerWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Night OS Installer")
        self.set_default_size(980, 700)
        self.plan = InstallPlan()
        self.disks = []
        self.build_ui()

    def build_ui(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Night OS Installer"))
        root.append(header)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_vexpand(True)
        root.append(self.stack)

        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        nav.set_margin_start(16); nav.set_margin_end(16)
        nav.set_margin_top(12); nav.set_margin_bottom(12)
        self.back_btn = Gtk.Button(label="Назад")
        self.next_btn = Gtk.Button(label="Далее")
        self.next_btn.add_css_class("suggested-action")
        self.back_btn.connect("clicked", lambda *_: self.go(-1))
        self.next_btn.connect("clicked", lambda *_: self.go(1))
        nav.append(self.back_btn)
        spacer = Gtk.Box(); spacer.set_hexpand(True); nav.append(spacer)
        nav.append(self.next_btn)
        root.append(nav)

        self.pages = [
            ("welcome", self.page_welcome()),
            ("network", self.page_network()),
            ("disk", self.page_disk()),
            ("user", self.page_user()),
            ("desktop", self.page_desktop()),
            ("apps", self.page_apps()),
            ("summary", self.page_summary()),
            ("install", self.page_install()),
        ]
        for name, w in self.pages:
            self.stack.add_named(w, name)
        self.index = 0
        self.sync_nav()

    def page_wrap(self, title, subtitle):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(24); box.set_margin_bottom(24)
        box.set_margin_start(48); box.set_margin_end(48)
        t = Gtk.Label(label=title)
        t.add_css_class("title-1"); t.set_halign(Gtk.Align.START)
        s = Gtk.Label(label=subtitle)
        s.add_css_class("dim-label"); s.set_halign(Gtk.Align.START)
        s.set_wrap(True)
        box.append(t); box.append(s)
        return box

    def page_welcome(self):
        box = self.page_wrap("Добро пожаловать в Night OS",
            "Arch-based дистрибутив с KDE Plasma и Niri, Night Store, питомцами и кастомным загрузчиком.")
        logo = Gtk.Label(label="🌙  NIGHT OS")
        logo.add_css_class("title-1")
        logo.set_margin_top(20); logo.set_margin_bottom(10)
        box.append(logo)

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        box.append(grid)
        grid.attach(Gtk.Label(label="Язык/локаль", xalign=0), 0, 0, 1, 1)
        self.locale_entry = Gtk.Entry(text=self.plan.locale); grid.attach(self.locale_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Часовой пояс", xalign=0), 0, 1, 1, 1)
        self.tz_entry = Gtk.Entry(text=self.plan.timezone); grid.attach(self.tz_entry, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Раскладка клавиатуры", xalign=0), 0, 2, 1, 1)
        self.kb_entry = Gtk.Entry(text=self.plan.keyboard); grid.attach(self.kb_entry, 1, 2, 1, 1)

        hint = Gtk.Label(label="Night OS ставится как основная система. Если найден Windows — загрузчик предложит dual-boot.")
        hint.set_wrap(True); hint.add_css_class("dim-label"); hint.set_margin_top(16)
        box.append(hint)
        return box

    def page_network(self):
        box = self.page_wrap("Сеть", "Проверь подключение. Для установки нужны интернет и зеркала Arch.")
        self.net_status = Gtk.Label(label="Статус: не проверено")
        self.net_status.set_halign(Gtk.Align.START)
        box.append(self.net_status)
        btn = Gtk.Button(label="Проверить соединение")
        btn.connect("clicked", self.check_network)
        btn.set_halign(Gtk.Align.START)
        box.append(btn)
        return box

    def check_network(self, *_):
        self.net_status.set_text("Проверяю...")
        def work():
            try:
                sh("ping -c1 -W3 archlinux.org", capture=True)
                msg = "Статус: онлайн (archlinux.org доступен)"
            except Exception as e:
                msg = f"Статус: нет сети ({e})"
            GLib.idle_add(self.net_status.set_text, msg)
        threading.Thread(target=work, daemon=True).start()

    def page_disk(self):
        box = self.page_wrap("Разметка диска", "Выбери диск и режим. Авто-разметка сотрёт выбранный диск. Ручная — выбери готовые разделы (как в CachyOS).")
        self.disk_combo = Gtk.ComboBoxText()
        self.disk_refresh = Gtk.Button(label="Обновить")
        self.disk_refresh.connect("clicked", lambda *_: self.refresh_disks())
        row = Gtk.Box(spacing=8)
        row.append(self.disk_combo); row.append(self.disk_refresh)
        box.append(row)

        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append("erase", "Стереть диск (авто-разметка, рекомендуется)")
        self.mode_combo.append("manual", "Ручная разметка (выбрать разделы)")
        self.mode_combo.set_active_id("erase")
        self.mode_combo.connect("changed", lambda *_: self._toggle_manual())
        box.append(self.mode_combo)

        self.firmware_label = Gtk.Label(xalign=0)
        box.append(self.firmware_label)
        self.win_label = Gtk.Label(xalign=0, wrap=True)
        box.append(self.win_label)

        self.manual_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(self.manual_box)
        self.part_root_combo = Gtk.ComboBoxText()
        self.part_efi_combo = Gtk.ComboBoxText()
        self.part_home_combo = Gtk.ComboBoxText()
        self.fmt_root = Gtk.CheckButton(label="Форматировать root как ext4")
        self.fmt_root.set_active(True)
        self.fmt_efi = Gtk.CheckButton(label="Форматировать EFI как FAT32 (только для нового EFI)")
        self.fmt_efi.set_active(False)
        self.part_swap_combo = Gtk.ComboBoxText()
        self.gparted_btn = Gtk.Button(label="Открыть GParted для разметки")
        self.gparted_btn.connect("clicked", lambda *_: subprocess.Popen(["sh","-c","gparted & disown"]))
        self.manual_box.append(Gtk.Label(label="Root раздел (обязательно):", xalign=0))
        self.manual_box.append(self.part_root_combo)
        self.manual_box.append(self.fmt_root)
        self.manual_box.append(Gtk.Label(label="EFI раздел (UEFI; для dual-boot с Windows выбери существующий EFI и НЕ форматируй):", xalign=0))
        self.manual_box.append(self.part_efi_combo)
        self.manual_box.append(self.fmt_efi)
        self.manual_box.append(Gtk.Label(label="Swap раздел (опционально):", xalign=0))
        self.manual_box.append(self.part_swap_combo)
        self.manual_box.append(Gtk.Label(label="Home раздел (опционально, не форматируется):", xalign=0))
        self.manual_box.append(self.part_home_combo)
        self.manual_box.append(self.gparted_btn)
        note = Gtk.Label(xalign=0, wrap=True)
        note.add_css_class("dim-label")
        note.set_text("Ручной режим (как в CachyOS/Calamares): создай/выбери разделы в GParted, нажми Обновить, назначь root/EFI/swap/home. Windows-разделы не трогаем; os-prober добавит их в GRUB. Для dual-boot укажи существующий EFI.")
        self.manual_box.append(note)

        self.refresh_disks()
        self._toggle_manual()
        return box

    def _toggle_manual(self):
        manual = (self.mode_combo.get_active_id() == "manual")
        self.manual_box.set_visible(manual)

    def refresh_disks(self, *_):
        self.disk_combo.remove_all()
        try:
            self.disks = list_disks()
        except Exception as e:
            self.disks = []
            self.win_label.set_text(f"Ошибка чтения дисков: {e}")
            return
        for d in self.disks:
            size_gb = d["size"] / (1024**3)
            self.disk_combo.append(d["path"], f"{d['path']} — {d['model']} ({size_gb:.1f} GiB)")
        if self.disks:
            self.disk_combo.set_active(0)
        self.win_label.set_text("Обнаружен Windows/NTFS: да (os-prober добавит в GRUB)" if has_windows()
                                else "Windows не обнаружен (можно dual-boot позже, os-prober включён)")

    def page_user(self):
        box = self.page_wrap("Пользователь", "Создай учётную запись. Пароль root можно оставить пустым (будет заблокирован).")
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        box.append(grid)
        self.host_entry = Gtk.Entry(text=self.plan.hostname)
        self.user_entry = Gtk.Entry(text=self.plan.username)
        self.pass_entry = Gtk.PasswordEntry(); self.pass_entry.set_show_peek_icon(True)
        self.root_entry = Gtk.PasswordEntry(); self.root_entry.set_show_peek_icon(True)
        self.auto_login = Gtk.CheckButton(label="Автовход в сессию")
        self.auto_login.set_active(self.plan.autologin)
        rows = [("Имя хоста", self.host_entry), ("Имя пользователя", self.user_entry),
                ("Пароль пользователя", self.pass_entry), ("Пароль root (опц.)", self.root_entry)]
        for i, (label, w) in enumerate(rows):
            grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            grid.attach(w, 1, i, 1, 1)
        box.append(self.auto_login)
        return box

    def page_desktop(self):
        box = self.page_wrap("Оболочка", "Выбери окружение. Можно поставить оба и выбирать на экране входа.")
        self.de_combo = Gtk.ComboBoxText()
        self.de_combo.append("kde", "KDE Plasma 6 (полноценный DE, как CachyOS)")
        self.de_combo.append("niri", "Niri (тайлинговый Wayland-композитор, с кастомными настройками)")
        self.de_combo.append("both", "Оба (KDE Plasma + Niri) — рекомендуется")
        self.de_combo.set_active_id("both")
        box.append(self.de_combo)
        note = Gtk.Label(label="Niri получит готовый конфиг, waybar, fuzzel, mako, Night Settings для GUI-настройки.")
        note.set_wrap(True); note.add_css_class("dim-label")
        box.append(note)
        return box

    def page_apps(self):
        box = self.page_wrap("Приложения и компоненты", "Базовые приложения ставятся всегда. Отметь дополнительные.")
        box.append(Gtk.Label(label="Компоненты системы:", xalign=0))
        self.chk_flatpak = Gtk.CheckButton(label="Flatpak + Flathub (магазин/пакеты Flatpak)")
        self.chk_flatpak.set_active(True)
        self.chk_yay = Gtk.CheckButton(label="yay — AUR helper (доступ к Arch User Repository)")
        self.chk_yay.set_active(True)
        for w in (self.chk_flatpak, self.chk_yay):
            box.append(w)

        box.append(Gtk.Separator(margin_top=6, margin_bottom=6))
        box.append(Gtk.Label(label="Приложения:", xalign=0))
        self.chk_roblox = Gtk.CheckButton(label="Roblox на Linux (Sober, устанавливается через Flatpak)")
        self.chk_roblox.set_active(False)
        self.chk_opencode = Gtk.CheckButton(label="OpenCode Desktop / GambiarraInfinite (приложение, через которое ты работаешь)")
        self.chk_opencode.set_active(True)
        self.chk_gaming = Gtk.CheckButton(label="Игровой набор (Steam, Lutris, MangoHud, Gamemode)")
        self.chk_gaming.set_active(False)
        self.chk_office = Gtk.CheckButton(label="Офис (LibreOffice)")
        self.chk_office.set_active(True)
        for w in (self.chk_roblox, self.chk_opencode, self.chk_gaming, self.chk_office):
            box.append(w)

        box.append(Gtk.Separator(margin_top=6, margin_bottom=6))
        box.append(Gtk.Label(label="Питомцы на рабочем столе / в загрузчике:", xalign=0))
        self.chk_luna = Gtk.CheckButton(label="Луна (с ручками и ножками)"); self.chk_luna.set_active(True)
        self.chk_cat = Gtk.CheckButton(label="Кот (можно менять цвет кожи/глаз)"); self.chk_cat.set_active(True)
        self.chk_goose = Gtk.CheckButton(label="Гусь"); self.chk_goose.set_active(False)
        for w in (self.chk_luna, self.chk_cat, self.chk_goose): box.append(w)

        box.append(Gtk.Label(label="Стиль загрузчика:", xalign=0))
        self.boot_combo = Gtk.ComboBoxText()
        self.boot_combo.append("liquid-glass", "Жидкое стекло (liquid glass)")
        self.boot_combo.append("minimal", "Минималистичный")
        self.boot_combo.set_active_id("liquid-glass")
        box.append(self.boot_combo)
        return box

    def page_summary(self):
        box = self.page_wrap("Сводка", "Проверь настройки перед установкой. Установка начнётся по кнопке 'Установить'.")
        self.summary_label = Gtk.Label(label="")
        self.summary_label.set_halign(Gtk.Align.START)
        self.summary_label.set_valign(Gtk.Align.START)
        self.summary_label.set_selectable(True)
        self.summary_label.set_wrap(True)
        self.summary_label.set_markup("<tt>...</tt>")
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_child(self.summary_label)
        box.append(scroll)
        return box

    def page_install(self):
        box = self.page_wrap("Установка", "Night OS устанавливается. Не выключай компьютер.")
        self.progress = Gtk.ProgressBar(show_text=True)
        box.append(self.progress)
        self.log_buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=self.log_buf, editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_child(tv)
        box.append(scroll)
        return box

    def collect(self):
        p = self.plan
        p.locale = self.locale_entry.get_text().strip() or p.locale
        p.timezone = self.tz_entry.get_text().strip() or p.timezone
        p.keyboard = self.kb_entry.get_text().strip() or p.keyboard
        disk_id = self.disk_combo.get_active_id()
        if disk_id: p.disk = disk_id
        p.mode = self.mode_combo.get_active_id() or "erase"
        p.filesystem = self.fs_combo.get_active_id() or "btrfs"
        p.swap_gb = int(self.swap_spin.get_value())
        p.manual_root = self.part_root_combo.get_active_id() or "" if hasattr(self,'part_root_combo') else ""
        p.manual_efi = self.part_efi_combo.get_active_id() or "" if hasattr(self,'part_efi_combo') else ""
        p.manual_home = self.part_home_combo.get_active_id() or "" if hasattr(self,'part_home_combo') else ""
        p.manual_swap = ""
        p.manual_format_root = self.fmt_root.get_active() if hasattr(self,'fmt_root') else True
        p.manual_format_efi = self.fmt_efi.get_active() if hasattr(self,'fmt_efi') else False
        p.hostname = self.host_entry.get_text().strip() or p.hostname
        p.username = self.user_entry.get_text().strip() or p.username
        p.password = self.pass_entry.get_text()
        p.root_password = self.root_entry.get_text()
        p.autologin = self.auto_login.get_active()
        p.desktop = self.de_combo.get_active_id() or "both"
        p.install_flatpak = self.chk_flatpak.get_active()
        p.install_yay = self.chk_yay.get_active()
        p.install_roblox = self.chk_roblox.get_active()
        p.install_opencode = self.chk_opencode.get_active()
        p.install_gaming = self.chk_gaming.get_active()
        p.install_office = self.chk_office.get_active()
        p.pet_luna = self.chk_luna.get_active()
        p.pet_cat = self.chk_cat.get_active()
        p.pet_goose = self.chk_goose.get_active()
        p.bootloader_style = self.boot_combo.get_active_id() or "liquid-glass"
        return p

    def go(self, delta):
        if delta == 1:
            self.collect()
            # validation
            if self.pages[self.index][0] == "user":
                if not self.plan.username or not self.plan.password:
                    self.toast("Укажи имя пользователя и пароль.")
                    return
            if self.pages[self.index][0] == "disk":
                if not self.plan.disk:
                    self.toast("Выбери диск.")
                    return
            if self.pages[self.index][0] == "summary":
                self.start_install()
                return
        self.index = max(0, min(len(self.pages)-1, self.index + delta))
        name = self.pages[self.index][0]
        if name == "summary":
            self.collect()
            self.summary_label.set_markup(f"<tt>{GLib.markup_escape_text(self.plan.summary())}</tt>")
        self.stack.set_visible_child_name(name)
        self.sync_nav()

    def sync_nav(self):
        name = self.pages[self.index][0]
        self.back_btn.set_sensitive(self.index > 0 and name != "install")
        if name == "summary":
            self.next_btn.set_label("Установить")
        elif name == "install":
            self.next_btn.set_label("Установка...")
            self.next_btn.set_sensitive(False)
        else:
            self.next_btn.set_label("Далее")
            self.next_btn.set_sensitive(True)

    def toast(self, msg):
        d = Adw.MessageDialog(transient_for=self, heading="Night OS Installer", body=msg)
        d.add_response("ok", "OK"); d.present()

    def log(self, line):
        GLib.idle_add(self._log, line)
    def _log(self, line):
        end = self.log_buf.get_end_iter()
        self.log_buf.insert(end, line + "\n")
        mark = self.log_buf.create_mark(None, self.log_buf.get_end_iter(), False)
        # scroll
        return False
    def set_progress(self, frac, text):
        GLib.idle_add(self.progress.set_fraction, frac)
        GLib.idle_add(self.progress.set_text, text)

    def start_install(self):
        self.index = len(self.pages) - 1
        self.stack.set_visible_child_name("install")
        self.sync_nav()
        threading.Thread(target=self.run_install, daemon=True).start()

    def run_install(self):
        p = self.plan
        try:
            self.do_install(p)
            self.set_progress(1.0, "Готово")
            self.log("Установка завершена. Перезагрузись.")
            GLib.idle_add(self.toast, "Установка завершена. Перезагрузите компьютер.")
        except Exception as e:
            self.log(f"ОШИБКА: {e}")
            self.set_progress(0.0, "Ошибка")
            GLib.idle_add(self.toast, f"Ошибка установки: {e}")

    def run(self, cmd):
        self.log(f"$ {cmd if isinstance(cmd,str) else ' '.join(cmd)}")
        proc = subprocess.Popen(cmd, shell=isinstance(cmd, str),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            self.log(line.rstrip())
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"command failed: {cmd}")

    def do_install(self, p):
        # REAL INSTALL - runs on live Arch ISO as root
        steps = [
            (0.02, "Проверка окружения", None),
            (0.05, "Разметка диска", lambda: self.step_partition(p)),
            (0.15, "Монтирование", lambda: self.step_mount(p)),
            (0.25, "Установка базовой системы (pacstrap)", lambda: self.step_pacstrap(p)),
            (0.45, "fstab", lambda: self.step_fstab(p)),
            (0.50, "Настройка системы", lambda: self.step_configure(p)),
            (0.65, "Пользователь и сервисы", lambda: self.step_user_services(p)),
            (0.75, "Загрузчик GRUB (liquid glass) + os-prober", lambda: self.step_bootloader(p)),
            (0.85, "Night OS компоненты (store/welcome/pets/settings)", lambda: self.step_night_components(p)),
            (0.93, "Доп. компоненты (Flatpak/yay/Roblox/OpenCode)", lambda: self.step_extras(p)),
            (0.98, "Финализация", lambda: self.step_finalize(p)),
        ]
        for frac, label, fn in steps:
            self.set_progress(frac, label)
            self.log(f"== {label} ==")
            if fn: fn()
        self.set_progress(1.0, "Готово")

    def step_partition(self, p):
        disk = p.disk
        if p.mode == "manual":
            self.log("Ручной режим: используем выбранные разделы.")
            p._root_part = (p.manual_root or "").strip()
            p._efi_part = (p.manual_efi or "").strip() or None
            p._swap_part = (p.manual_swap or "").strip() or None
            if not p._root_part:
                raise RuntimeError("Укажи корневой раздел (root) для ручной разметки")
            # format as requested
            if getattr(p, "manual_format_root", False):
                if p.filesystem == "btrfs":
                    self.run(f"mkfs.btrfs -f -L NIGHTOS {p._root_part}")
                else:
                    self.run(f"mkfs.ext4 -F -L NIGHTOS {p._root_part}")
            else:
                self.log("Корневой раздел не форматируется (сохраняем данные — убедись, что это пустой/совместимый FS).")
            if p._efi_part and getattr(p, "manual_format_efi", False):
                self.run(f"mkfs.fat -F32 {p._efi_part}")
            if p._swap_part:
                self.run(f"mkswap {p._swap_part} || true")
            return
        # wipe and create GPT: EFI (512M) + swap + root
        self.run(f"sgdisk --zap-all {disk}")
        if p.efi:
            self.run(f"parted -s {disk} mklabel gpt")
            self.run(f"parted -s {disk} mkpart ESP fat32 1MiB 513MiB")
            self.run(f"parted -s {disk} set 1 esp on")
            if p.swap_gb > 0:
                self.run(f"parted -s {disk} mkpart swap linux-swap 513MiB {513 + p.swap_gb*1024}MiB")
                self.run(f"parted -s {disk} mkpart root {p.filesystem} {513 + p.swap_gb*1024}MiB 100%")
            else:
                self.run(f"parted -s {disk} mkpart root {p.filesystem} 513MiB 100%")
        else:
            self.run(f"parted -s {disk} mklabel msdos")
            if p.swap_gb > 0:
                self.run(f"parted -s {disk} mkpart primary linux-swap 1MiB {1 + p.swap_gb*1024}MiB")
                self.run(f"parted -s {disk} mkpart primary {p.filesystem} {1 + p.swap_gb*1024}MiB 100%")
            else:
                self.run(f"parted -s {disk} mkpart primary {p.filesystem} 1MiB 100%")
        self.run("partprobe || true")
        # resolve partition names (nvme/mmcblk use pN)
        sep = "p" if re.search(r"(nvme|mmcblk|loop)", disk) else ""
        if p.efi:
            p._efi_part = f"{disk}{sep}1"
            if p.swap_gb > 0:
                p._swap_part = f"{disk}{sep}2"
                p._root_part = f"{disk}{sep}3"
            else:
                p._swap_part = None
                p._root_part = f"{disk}{sep}2"
        else:
            if p.swap_gb > 0:
                p._swap_part = f"{disk}{sep}1"
                p._root_part = f"{disk}{sep}2"
            else:
                p._swap_part = None
                p._root_part = f"{disk}{sep}1"
            p._efi_part = None
        # format
        if p.mode == "manual":
            # manual: format root if ext4/btrfs chosen (user selected partition explicitly)
            if p.filesystem == "btrfs":
                self.run(f"mkfs.btrfs -f -L NIGHTOS {p._root_part}")
            else:
                self.run(f"mkfs.ext4 -F -L NIGHTOS {p._root_part}")
            # do NOT format EFI in manual (might be shared with Windows) unless it's empty - skip
            if p._swap_part:
                self.run(f"mkswap {p._swap_part}")
            return
        if p.efi and p._efi_part:
            self.run(f"mkfs.fat -F32 {p._efi_part}")
        if p._swap_part:
            self.run(f"mkswap {p._swap_part}")
        if p.filesystem == "btrfs":
            self.run(f"mkfs.btrfs -f -L NIGHTOS {p._root_part}")
        else:
            self.run(f"mkfs.ext4 -F -L NIGHTOS {p._root_part}")

    def step_mount(self, p):
        if p.filesystem == "btrfs":
            self.run(f"mount {p._root_part} /mnt")
            # clean old subvols on fresh format
            try:
                out = subprocess.run(["btrfs","subvolume","list","/mnt"], capture_output=True, text=True)
                for line in out.stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 9:
                        sub = parts[-1]
                        if sub in ("@","@home"):
                            self.run(f"btrfs subvolume delete /mnt/{sub}", check=False)
            except Exception:
                pass
            self.run("btrfs subvolume create /mnt/@")
            self.run("btrfs subvolume create /mnt/@home")
            self.run("umount /mnt")
            self.run(f"mount -o subvol=@,compress=zstd,noatime {p._root_part} /mnt")
            self.run("mkdir -p /mnt/home")
            self.run(f"mount -o subvol=@home,compress=zstd,noatime {p._root_part} /mnt/home")
        else:
            self.run(f"mount {p._root_part} /mnt")
        if p._efi_part:
            self.run("mkdir -p /mnt/boot/efi")
            self.run(f"mount {p._efi_part} /mnt/boot/efi")
        if p._swap_part:
            self.run(f"swapon {p._swap_part}")

    def step_pacstrap(self, p):
        pkgs = [
            "base","linux","linux-firmware","linux-headers","networkmanager","sudo","vim","nano",
            "git","wget","curl","grub","efibootmgr","os-prober","ntfs-3g","dosfstools","btrfs-progs",
            "xfsprogs","e2fsprogs","pipewire","pipewire-pulse","pipewire-alsa","wireplumber",
            "mesa","vulkan-intel","vulkan-radeon","bluez","bluez-utils","xdg-user-dirs","fastfetch",
            "starship","zsh","zsh-completions","firefox","kate","mpv","imv","alacritty","foot",
            "noto-fonts","noto-fonts-cjk","noto-fonts-emoji","ttf-jetbrains-mono-nerd","papirus-icon-theme",
            "python","python-gobject","gtk4","libadwaita","python-yaml","python-requests","flatpak"
        ]
        if p.desktop in ("kde","both"):
            pkgs += ["plasma-meta","sddm","sddm-kcm","konsole","dolphin","ark","gwenview","spectacle","kate"]
        if p.desktop in ("niri","both"):
            pkgs += ["niri","xwayland-satellite","waybar","fuzzel","mako","swaylock","swaybg",
                     "xdg-desktop-portal-gtk","xdg-desktop-portal-gnome","wl-clipboard","grim","slurp","polkit-gnome","brightnessctl",
                     "greetd","greetd-tuigreet"]
        if p.install_gaming:
            pkgs += ["steam","lutris","mangohud","gamemode","lib32-mesa","lib32-vulkan-intel","lib32-vulkan-radeon"]
        if p.install_office:
            pkgs += ["libreoffice-fresh"]
        # dedupe
        pkgs = sorted(set(pkgs))
        self.run("pacstrap -K /mnt " + " ".join(pkgs))

    def step_fstab(self, p):
        self.run("genfstab -U /mnt >> /mnt/etc/fstab")

    def chroot(self, cmd):
        self.run(f"arch-chroot /mnt /bin/bash -c {json.dumps(cmd)}")

    def step_configure(self, p):
        self.chroot(f"ln -sf /usr/share/zoneinfo/{p.timezone} /etc/localtime && hwclock --systohc")
        self.chroot(f"echo '{p.locale} UTF-8' >> /etc/locale.gen && locale-gen")
        self.chroot(f"echo 'LANG={p.locale}' > /etc/locale.conf")
        self.chroot(f"echo 'KEYMAP={p.keyboard}' > /etc/vconsole.conf")
        self.chroot(f"echo '{p.hostname}' > /etc/hostname")
        hosts = f"127.0.0.1 localhost\n::1 localhost\n127.0.1.1 {p.hostname}.localdomain {p.hostname}\n"
        self.run(f"cat > /mnt/etc/hosts << 'EOF'\n{hosts}EOF")
        # mkinitcpio
        self.chroot("mkinitcpio -P")

    def step_user_services(self, p):
        if p.root_password:
            self.chroot(f"echo 'root:{p.root_password}' | chpasswd")
        else:
            self.chroot("passwd -l root")
        self.chroot(f"useradd -m -G wheel,audio,video,input,storage,optical -s /bin/zsh {p.username}")
        self.chroot(f"echo '{p.username}:{p.password}' | chpasswd")
        self.chroot("sed -i 's/^# %wheel ALL=(ALL:ALL) ALL/%wheel ALL=(ALL:ALL) ALL/' /etc/sudoers")
        # display manager / greeter
        if p.desktop == "kde":
            self.chroot("systemctl enable sddm.service")
        elif p.desktop == "niri":
            self.chroot("systemctl enable greetd.service")
        else:  # both: SDDM handles Plasma + Niri session entries
            self.chroot("systemctl enable sddm.service")
        self.chroot("systemctl enable NetworkManager.service")
        self.chroot("systemctl enable bluetooth.service || true")
        if p.install_audio:
            self.chroot("systemctl --global enable pipewire pipewire-pulse wireplumber || true")
        # copy skel into user home
        self.chroot(f"cp -a /etc/skel/. /home/{p.username}/ && chown -R {p.username}:{p.username} /home/{p.username}")
        # branding on shell login
        prof = "/mnt/etc/profile.d/nightos-logo.sh"
        with open(prof,"w") as f:
            f.write("#!/bin/bash\n[ -t 1 ] && command -v fastfetch >/dev/null 2>&1 && fastfetch\n")
        os.chmod(prof,0o755)

    def step_bootloader(self, p):
        if p.efi:
            self.chroot("grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=NightOS --recheck")
        else:
            self.chroot(f"grub-install --target=i386-pc {p.disk} --recheck")
        self.chroot("mkdir -p /boot/grub/themes/night-glass")
        # ensure os-prober enabled (GRUB 2.06+ disables it by default)
        self.chroot("grep -q '^GRUB_DISABLE_OS_PROBER' /etc/default/grub && sed -i 's/^GRUB_DISABLE_OS_PROBER=.*/GRUB_DISABLE_OS_PROBER=false/' /etc/default/grub || echo 'GRUB_DISABLE_OS_PROBER=false' >> /etc/default/grub")
        style = getattr(p, 'bootloader_style', 'liquid-glass')
        if style == 'liquid-glass':
            self.chroot("sed -i 's|^#\\?GRUB_THEME=.*|GRUB_THEME=/boot/grub/themes/night-glass/theme.txt|' /etc/default/grub || echo 'GRUB_THEME=/boot/grub/themes/night-glass/theme.txt' >> /etc/default/grub")
        else:
            self.chroot("sed -i 's|^GRUB_THEME=.*|#GRUB_THEME=|' /etc/default/grub || true")
        self.chroot("sed -i 's/^#\\?GRUB_GFXMODE=.*/GRUB_GFXMODE=1920x1080,auto/' /etc/default/grub")
        self.chroot("sed -i 's/^#\\?GRUB_GFXPAYLOAD_LINUX=.*/GRUB_GFXPAYLOAD_LINUX=keep/' /etc/default/grub || echo 'GRUB_GFXPAYLOAD_LINUX=keep' >> /etc/default/grub")
        self.chroot("sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=5/' /etc/default/grub")
        self.chroot("sed -i 's/^GRUB_TIMEOUT_STYLE=.*/GRUB_TIMEOUT_STYLE=menu/' /etc/default/grub || echo 'GRUB_TIMEOUT_STYLE=menu' >> /etc/default/grub")
        self.chroot("sed -i 's/^GRUB_DISTRIBUTOR=.*/GRUB_DISTRIBUTOR=\"Night OS\"/' /etc/default/grub")
        self.chroot("sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT=\"loglevel=3 quiet splash\"/' /etc/default/grub")
        # run os-prober to detect Windows/other OSes, then generate config
        self.chroot("os-prober || true")
        self.chroot("grub-mkconfig -o /boot/grub/grub.cfg")

    def step_night_components(self, p):
        # copy night-os payload from live ISO (packed into /opt/night-os on airootfs)
        src = "/opt/night-os"
        if os.path.isdir(src):
            self.run("mkdir -p /mnt/opt")
            self.run(f"cp -a {src} /mnt/opt/night-os")
        # copy system assets (logo, wallpapers, grub theme, configs)
        for d in ["/usr/share/night-os/logo.sh","/usr/share/night-os/logo-color.sh","/usr/share/night-os/logo.txt"]:
            if os.path.exists(d):
                self.run(f"mkdir -p /mnt/usr/share/night-os && cp -a {d} /mnt/usr/share/night-os/")
        # terminal logo hook
        if os.path.exists("/etc/profile.d/nightos-logo.sh"):
            self.run("mkdir -p /mnt/etc/profile.d && cp -a /etc/profile.d/nightos-logo.sh /mnt/etc/profile.d/")
        if os.path.isdir("/usr/share/night-os/bootloader"):
            self.run("mkdir -p /mnt/usr/share/night-os && cp -a /usr/share/night-os/bootloader /mnt/usr/share/night-os/")
        if os.path.isdir("/usr/share/backgrounds/nightos"):
            self.run("mkdir -p /mnt/usr/share/backgrounds && cp -a /usr/share/backgrounds/nightos /mnt/usr/share/backgrounds/")
        if os.path.isdir("/etc/night-os"):
            self.run("mkdir -p /mnt/etc && cp -a /etc/night-os /mnt/etc/")
        # skel (niri/waybar/alacritty/gtk configs) so first login is ready
        if os.path.isdir("/etc/skel/.config"):
            self.run("mkdir -p /mnt/etc/skel && cp -a /etc/skel/. /mnt/etc/skel/")
        # wrappers
        mapping = {
            "night-store": "/opt/night-os/night-store/src/night-store.py",
            "night-settings": "/opt/night-os/night-settings/src/night-settings.py",
            "night-welcome": "/opt/night-os/night-welcome/src/night-welcome.py",
            "night-pets": "/opt/night-os/night-pets/src/night-pets.py",
            "nightos-installer": "/opt/night-os/installer/nightos-installer.py",
        }
        for name, target in mapping.items():
            wrapper = f"/mnt/usr/local/bin/{name}"
            with open(wrapper, "w") as f:
                f.write(f"#!/usr/bin/env bash\nexec /usr/bin/python3 {target} \"$@\"\n")
            os.chmod(wrapper, 0o755)
        # desktop entries
        self.run("mkdir -p /mnt/usr/share/applications")
        for de in ["night-store/data/night-store.desktop", "night-settings/data/night-settings.desktop"]:
            srcp = f"/opt/night-os/{de}"
            if os.path.exists(srcp):
                shutil.copy(srcp, f"/mnt/usr/share/applications/{os.path.basename(srcp)}")
        # branding + logo + wallpaper
        self.run("mkdir -p /mnt/usr/share/night-os /mnt/usr/share/backgrounds/nightos")
        for asset_src, asset_dst in [
            ("/opt/night-os/branding/logo/nightos-logo.txt", "/mnt/usr/share/night-os/logo.txt"),
            ("/opt/night-os/branding/logo/nightos-logo-color.sh", "/mnt/usr/share/night-os/logo-color.sh"),
            ("/opt/night-os/branding/wallpapers/night-glass.png", "/mnt/usr/share/backgrounds/nightos/night-glass.png"),
        ]:
            if os.path.exists(asset_src):
                os.makedirs(os.path.dirname(asset_dst), exist_ok=True)
                shutil.copy(asset_src, asset_dst)
        # grub theme + boot pets script
        self.run("mkdir -p /mnt/boot/grub/themes")
        if os.path.isdir("/opt/night-os/bootloader/theme/night-glass"):
            self.run("cp -a /opt/night-os/bootloader/theme/night-glass /mnt/boot/grub/themes/night-glass")
        if os.path.exists("/opt/night-os/scripts/night-boot-pets"):
            shutil.copy("/opt/night-os/scripts/night-boot-pets", "/mnt/usr/local/bin/night-boot-pets")
            os.chmod("/mnt/usr/local/bin/night-boot-pets", 0o755)
        # niri default config (skel + user home)
        niri_src = "/opt/night-os/configs/niri/config.kdl"
        if os.path.exists(niri_src):
            for base in ["/mnt/etc/skel", "/mnt/root", f"/mnt/home/{p.username}"]:
                d = f"{base}/.config/niri"
                os.makedirs(d, exist_ok=True)
                shutil.copy(niri_src, f"{d}/config.kdl")
        # seed user config from skel (useradd was before skel may have been complete)
        uhome = f"/mnt/home/{p.username}"
        if os.path.isdir("/mnt/etc/skel/.config"):
            self.run(f"cp -an /mnt/etc/skel/.config/. {uhome}/.config/ 2>/dev/null || true")
        # autostart first-boot welcome for user
        auto_dir = f"{uhome}/.config/autostart"
        os.makedirs(auto_dir, exist_ok=True)
        with open(f"{auto_dir}/night-welcome.desktop", "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Night OS Welcome\nExec=/usr/local/bin/night-welcome\nX-GNOME-Autostart-enabled=true\n")
        # autostart pets if selected
        if p.pet_luna or p.pet_cat or p.pet_goose:
            with open(f"{auto_dir}/night-pets.desktop", "w") as f:
                f.write("[Desktop Entry]\nType=Application\nName=Night Pets\nExec=/usr/local/bin/night-pets\nX-GNOME-Autostart-enabled=true\n")
        # write night-os config (system + user)
        conf = {
            "desktop": p.desktop,
            "theme": "dark",
            "accent": "#7c5cff",
            "wallpaper": "/usr/share/backgrounds/nightos/night-glow.jpg",
            "bootloader_style": p.bootloader_style,
            "firstboot_done": False,
            "pets": {"luna": p.pet_luna, "cat": p.pet_cat, "cat_skin": "black", "cat_eyes": "yellow", "goose": p.pet_goose}
        }
        os.makedirs("/mnt/etc/night-os", exist_ok=True)
        with open("/mnt/etc/night-os/config.json", "w") as f:
            json.dump(conf, f, ensure_ascii=False, indent=2)
        user_conf_dir = f"{uhome}/.config/night-os"
        os.makedirs(user_conf_dir, exist_ok=True)
        with open(f"{user_conf_dir}/config.json", "w") as f:
            json.dump(conf, f, ensure_ascii=False, indent=2)
        # also seed pets config
        pets_conf = {"enabled": True, "pets": {"luna": p.pet_luna, "cat": p.pet_cat, "goose": p.pet_goose},
                     "cat_skin": "black", "cat_eyes": "yellow", "speed": 1.0, "size": 1.0}
        with open(f"{user_conf_dir}/pets.json", "w") as f:
            json.dump(pets_conf, f, ensure_ascii=False, indent=2)
        # fix ownership
        self.chroot(f"chown -R {p.username}:{p.username} /home/{p.username}/.config")
        # enable boot pets hook regeneration
        self.chroot("chmod +x /usr/local/bin/night-boot-pets || true")

    def step_extras(self, p):
        if p.install_flatpak:
            self.chroot("flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true")
        if p.install_yay:
            # install yay from AUR as the new user
            self.chroot(f"su - {p.username} -c 'cd /tmp && git clone https://aur.archlinux.org/yay-bin.git && cd yay-bin && makepkg -si --noconfirm' || true")
        if p.install_roblox:
            # Sober is the maintained Roblox-on-Linux client, distributed via Flatpak
            self.chroot("flatpak install -y flathub org.vinegarhq.Sober || true")
        if p.install_opencode:
            # GambiarraInfinite/OpenCode desktop install via official script fallback to AppImage
            self.chroot("curl -fsSL https://opencode.ai/install | bash || true")
            # also place a desktop entry for GambiarraInfinite naming
            desktop = """[Desktop Entry]
Name=GambiarraInfinite (OpenCode)
Comment=Night OS coding agent
Exec=opencode-desktop
Icon=night-os
Terminal=false
Type=Application
Categories=Development;
"""
            os.makedirs("/mnt/usr/share/applications", exist_ok=True)
            with open("/mnt/usr/share/applications/gambiarra-infinite.desktop", "w") as f: f.write(desktop)

    def step_finalize(self, p):
        # ensure ownership of user home configs copied
        self.chroot(f"chown -R {p.username}:{p.username} /home/{p.username}")
        self.chroot("sync")


class InstallerApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
    def do_activate(self):
        win = InstallerWindow(self)
        win.present()

def main():
    # skip if already installed
    if os.path.exists("/etc/night-os/config.json"):
        try:
            c=json.load(open("/etc/night-os/config.json"))
            if c.get("installed"):
                print("Night OS already installed; installer disabled.")
                return
        except Exception:
            pass
    app = InstallerApp()
    app.run(sys.argv)

if __name__ == "__main__":
    main()
