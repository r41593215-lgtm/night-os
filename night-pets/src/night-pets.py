#!/usr/bin/env python3
"""Night Pets - desktop pets for Night OS (Wayland layer-shell / X11 fallback).

Pets: Luna (moon with hands/legs), Cat (color-customizable), Goose.
Behaviors: walk, idle, sleep, sit. Click pet for command menu.
Config: ~/.config/night-os/pets.json
"""
import json, os, random, math, time
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell
    HAS_LAYER = True
except Exception:
    LayerShell = None
    HAS_LAYER = False
from gi.repository import Gtk, Gdk, GLib, Gio

APP_ID = "io.nightos.Pets"
CONFIG_DIR = Path.home() / ".config/night-os"
CONFIG_PATH = CONFIG_DIR / "pets.json"
ASSET_DIR = Path("/usr/share/night-os/pets")
LOCAL_ASSET_DIR = Path(__file__).resolve().parents[2] / "branding" / "pets"


def load_cfg():
    cfg = {"enabled": True, "pets": {"luna": True, "cat": True, "goose": False},
           "cat": {"skin": "#2b2f3a", "eyes": "#7dd3fc", "belly": "#d8dee9", "size": 1.0, "enabled": True},
           "luna": {"glow": "#a78bfa", "size": 1.0, "enabled": True},
           "goose": {"size": 1.0, "enabled": False}, "speed": 1.0, "pet_scale": 1.0, "pet_speed": 1.0}
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text())
            # deep merge one level
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    # normalize shapes: settings app stores luna.enabled/cat.enabled/goose.enabled
    pets = cfg.get("pets", {})
    for name in ("luna","cat","goose"):
        sub = cfg.get(name, {})
        if isinstance(pets.get(name), bool):
            enabled = pets[name]
        else:
            enabled = True
        if isinstance(sub, dict) and "enabled" in sub:
            enabled = bool(sub["enabled"])
            pets[name] = enabled
        cfg.setdefault(name, {})["enabled"] = enabled
    cfg["pets"] = pets
    # alias keys from settings app
    cat = cfg.setdefault("cat", {})
    if "color" in cat and "skin" not in cat: cat["skin"] = cat["color"]
    if "eyes_color" in cat and "eyes" not in cat: cat["eyes"] = cat["eyes_color"]
    # global size/speed
    scale = float(cfg.get("pet_scale", cfg.get("scale", 1.0)))
    speed = float(cfg.get("pet_speed", cfg.get("speed", 1.0)))
    cfg["speed"] = speed
    for name in ("luna","cat","goose"):
        cfg.setdefault(name, {})
        cfg[name]["size"] = float(cfg[name].get("size", scale))
    cfg["_scale"] = scale
    return cfg


def save_cfg(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def asset(name):
    for base in [LOCAL_ASSET_DIR, ASSET_DIR]:
        p = base / name
        if p.exists():
            return str(p)
    return None


class Pet:
    def __init__(self, name, window, x=100, y=0, size=1.0, speed=1.0):
        self.name = name
        self.window = window
        self.x = float(x)
        self.y = float(y)
        self.vx = random.choice([-1, 1]) * random.uniform(0.6, 1.2) * speed
        self.size = size
        self.speed = speed
        self.state = "walk"  # walk, idle, sit, sleep
        self.state_until = time.time() + random.uniform(3, 8)
        self.facing = 1 if self.vx >= 0 else -1
        self.frame = 0
        self.width = int(120 * size)
        self.height = int(120 * size)
        self.ground_y = 0

    def tick(self, screen_w, ground_y):
        now = time.time()
        self.ground_y = ground_y
        if now >= self.state_until:
            self.pick_next_state()
        if self.state == "walk":
            self.x += self.vx
            if self.x < 0:
                self.x = 0; self.vx = abs(self.vx); self.facing = 1
            if self.x > screen_w - self.width:
                self.x = screen_w - self.width; self.vx = -abs(self.vx); self.facing = -1
            # occasional pause
            if random.random() < 0.005:
                self.state = "idle"; self.state_until = now + random.uniform(1.5, 4.0)
        self.frame += 1
        self.y = ground_y - self.height

    def pick_next_state(self):
        choices = ["walk", "walk", "idle", "sit", "sleep"]
        self.state = random.choice(choices)
        dur = {"walk": (4, 10), "idle": (1.5, 4), "sit": (3, 8), "sleep": (5, 15)}[self.state]
        self.state_until = time.time() + random.uniform(*dur)
        if self.state == "walk" and abs(self.vx) < 0.2:
            self.vx = random.choice([-1, 1]) * random.uniform(0.6, 1.2) * self.speed
        if self.state == "walk":
            self.facing = 1 if self.vx >= 0 else -1

    def command(self, cmd):
        now = time.time()
        if cmd == "sleep":
            self.state = "sleep"; self.state_until = now + 99999
        elif cmd == "sit":
            self.state = "sit"; self.state_until = now + 99999
        elif cmd == "walk":
            self.state = "walk"; self.state_until = now + random.uniform(5, 12)
            if abs(self.vx) < 0.2:
                self.vx = random.choice([-1, 1]) * random.uniform(0.6, 1.2) * self.speed
            self.facing = 1 if self.vx >= 0 else -1
        elif cmd == "wake":
            self.state = "idle"; self.state_until = now + random.uniform(1, 2)

    def label(self):
        names = {"luna": "Luna", "cat": "Cat", "goose": "Goose"}
        return names.get(self.name, self.name)

class PetWindow(Gtk.Window):
    def __init__(self, app, cfg):
        super().__init__(application=app)
        self.cfg = cfg
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_title("Night Pets")
        # transparent-ish background; compositor handles actual transparency
        self.set_default_size(400, 140)

        self.area = Gtk.DrawingArea()
        self.area.set_content_width(400)
        self.area.set_content_height(140)
        self.area.set_draw_func(self.on_draw)
        self.set_child(self.area)

        click = Gtk.GestureClick()
        click.connect("pressed", self.on_click)
        self.area.add_controller(click)

        motion = Gtk.EventControllerMotion()
        self.area.add_controller(motion)

        self.pets = []
        self.screen_w = 1920
        self.ground_y = 130
        self.spawn_pets()

        if HAS_LAYER:
            LayerShell.init_for_window(self)
            LayerShell.set_layer(self, LayerShell.Layer.TOP)
            LayerShell.set_anchor(self, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_anchor(self, LayerShell.Edge.LEFT, True)
            LayerShell.set_anchor(self, LayerShell.Edge.RIGHT, True)
            LayerShell.set_exclusive_zone(self, -1)  # don't reserve space
            LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.NONE)
            # margin bottom 0 so pets sit on bottom edge
            LayerShell.set_margin(self, LayerShell.Edge.BOTTOM, 0)

        # get monitor size
        display = Gdk.Display.get_default()
        if display:
            monitors = display.get_monitors()
            if monitors.get_n_items() > 0:
                m = monitors.get_item(0)
                geo = m.get_geometry()
                self.screen_w = geo.width
                self.area.set_content_width(self.screen_w)

        GLib.timeout_add(33, self.tick)  # ~30fps

    def spawn_pets(self):
        self.pets = []
        x = 80
        speed = float(self.cfg.get("speed", 1.0))
        for name, key in [("luna", "luna"), ("cat", "cat"), ("goose", "goose")]:
            if self.cfg.get("pets", {}).get(key, False):
                pcfg = self.cfg.get(name, {})
                size = float(pcfg.get("size", 1.0))
                p = Pet(name, self, x=x, size=size, speed=speed)
                self.pets.append(p)
                x += int(160 * size) + 40

    def tick(self):
        for p in self.pets:
            p.tick(self.screen_w, self.ground_y)
        self.area.queue_draw()
        return True

    def on_click(self, gesture, n_press, x, y):
        # find which pet was clicked
        for p in self.pets:
            if p.x <= x <= p.x + p.width and (p.y - 10) <= y <= (p.y + p.height + 10):
                self.show_menu(p, x, y)
                return

    def show_menu(self, pet, x, y):
        menu = Gio.Menu()
        menu.append(f"{pet.label()}: Walk", f"win.petcmd('{pet.name}|walk')")
        menu.append(f"{pet.label()}: Sit", f"win.petcmd('{pet.name}|sit')")
        menu.append(f"{pet.label()}: Sleep", f"win.petcmd('{pet.name}|sleep')")
        menu.append(f"{pet.label()}: Wake", f"win.petcmd('{pet.name}|wake')")
        menu.append("Hide all pets", "win.hidepets")
        menu.append("Open pet settings", "win.opensettings")

        # simple popover attached to area
        pop = Gtk.PopoverMenu.new_from_model(menu)
        pop.set_parent(self.area)
        rect = Gdk.Rectangle()
        rect.x = int(x); rect.y = int(y); rect.width = 1; rect.height = 1
        pop.set_pointing_to(rect)
        pop.set_has_arrow(True)
        pop.popup()

        # install actions on window scope
        for name, cb in [("petcmd", self.action_petcmd), ("hidepets", self.action_hide),
                         ("opensettings", self.action_settings)]:
            if not self.lookup_action(name):
                if name == "petcmd":
                    act = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
                    act.connect("activate", cb)
                else:
                    act = Gio.SimpleAction.new(name, None)
                    act.connect("activate", cb)
                self.add_action(act)

    def action_petcmd(self, action, param):
        val = param.get_string()
        name, cmd = val.split("|", 1)
        for p in self.pets:
            if p.name == name:
                p.command(cmd)

    def action_hide(self, *_):
        self.cfg["enabled"] = False
        save_cfg(self.cfg)
        self.get_application().quit()

    def action_settings(self, *_):
        # launch the settings app on pets tab
        import subprocess
        subprocess.Popen(["night-settings", "--tab", "pets"])
    def on_draw(self, area, cr, w, h):
        # transparent clear
        cr.save()
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(0)  # CLEAR
        cr.paint()
        cr.restore()
        cr.set_operator(2)  # OVER

        # ground shadow line (subtle)
        cr.set_source_rgba(0, 0, 0, 0.15)
        cr.rectangle(0, h-6, w, 6)
        cr.fill()

        for p in self.pets:
            self.draw_pet(cr, p)

    def draw_pet(self, cr, p):
        cr.save()
        cr.translate(p.x + p.width/2, p.y + p.height/2)
        if p.facing < 0:
            cr.scale(-1, 1)
        s = p.size
        bob = math.sin(p.frame * 0.15) * 2 if p.state == "walk" else 0
        cr.translate(0, bob)

        if p.name == "luna":
            self.draw_luna(cr, p, s)
        elif p.name == "cat":
            self.draw_cat(cr, p, s)
        elif p.name == "goose":
            self.draw_goose(cr, p, s)

        # state label small
        if p.state in ("sleep", "sit"):
            cr.save()
            cr.scale(p.facing, 1)  # unflip text
            cr.set_source_rgba(1, 1, 1, 0.7)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(10)
            txt = "z z z" if p.state == "sleep" else "sits"
            cr.move_to(-12, -52*s)
            cr.show_text(txt)
            cr.restore()

        cr.restore()

    def draw_luna(self, cr, p, s):
        glow = self._hex_rgba(self.cfg.get("luna", {}).get("glow", "#a78bfa"))
        # glow
        cr.set_source_rgba(glow[0], glow[1], glow[2], 0.25)
        cr.arc(0, -10*s, 34*s, 0, 2*math.pi)
        cr.fill()
        # moon body (crescent-ish circle)
        cr.set_source_rgba(0.95, 0.93, 0.82, 1)
        cr.arc(0, -10*s, 26*s, 0, 2*math.pi)
        cr.fill()
        # shadow to make crescent
        cr.set_source_rgba(0.12, 0.10, 0.18, 0.95)
        cr.arc(10*s, -14*s, 22*s, 0, 2*math.pi)
        cr.fill()
        # little face
        cr.set_source_rgba(0.2, 0.18, 0.25, 1)
        cr.arc(-6*s, -16*s, 2*s, 0, 2*math.pi); cr.fill()
        cr.arc(4*s, -14*s, 2*s, 0, 2*math.pi); cr.fill()
        cr.arc(-1*s, -8*s, 2.5*s, 0, math.pi); cr.stroke()
        # legs
        leg_phase = math.sin(p.frame * 0.2) * 6*s if p.state == "walk" else 0
        cr.set_line_width(3*s)
        cr.set_source_rgba(0.9, 0.88, 0.78, 1)
        for dx, phase in [(-8*s, leg_phase), (8*s, -leg_phase)]:
            cr.move_to(dx, 14*s)
            cr.line_to(dx + phase*0.3, 38*s)
            cr.stroke()
        # arms
        arm_phase = math.sin(p.frame * 0.2) * 8*s if p.state == "walk" else ( -10*s if p.state == "sleep" else 0)
        for dx, side in [(-24*s, -1), (24*s, 1)]:
            cr.move_to(dx*0.7, -6*s)
            cr.line_to(dx + arm_phase*0.2*side, 6*s + (8*s if p.state == "sleep" else 0))
            cr.stroke()
        # sleepy zzz
        if p.state == "sleep":
            cr.set_source_rgba(glow[0], glow[1], glow[2], 0.9)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(12*s)
            cr.move_to(18*s, -34*s); cr.show_text("z")

    def draw_cat(self, cr, p, s):
        c = self.cfg.get("cat", {})
        skin = self._hex_rgba(c.get("skin", "#2b2f3a"))
        eyes = self._hex_rgba(c.get("eyes", "#7dd3fc"))
        belly = self._hex_rgba(c.get("belly", "#d8dee9"))
        # body
        cr.set_source_rgba(*skin)
        self._round_rect(cr, -20*s, -10*s, 40*s, 30*s, 10*s); cr.fill()
        # head
        cr.arc(0, -20*s, 18*s, 0, 2*math.pi); cr.fill()
        # ears
        for ex in [-12*s, 12*s]:
            cr.move_to(ex-6*s, -32*s); cr.line_to(ex, -46*s); cr.line_to(ex+6*s, -32*s); cr.close_path(); cr.fill()
            cr.set_source_rgba(belly[0], belly[1], belly[2], 0.6)
            cr.move_to(ex-3*s, -32*s); cr.line_to(ex, -40*s); cr.line_to(ex+3*s, -32*s); cr.close_path(); cr.fill()
            cr.set_source_rgba(*skin)
        # belly
        cr.set_source_rgba(*belly)
        cr.arc(0, 4*s, 10*s, 0, 2*math.pi); cr.fill()
        # eyes
        cr.set_source_rgba(*eyes)
        if p.state == "sleep":
            cr.set_line_width(2*s)
            for ex in [-6*s, 6*s]:
                cr.move_to(ex-3*s, -22*s); cr.line_to(ex+3*s, -22*s); cr.stroke()
        else:
            for ex in [-6*s, 6*s]:
                cr.arc(ex, -22*s, 2.8*s, 0, 2*math.pi); cr.fill()
            cr.set_source_rgba(0.1,0.1,0.1,1)
            for ex in [-6*s, 6*s]:
                cr.arc(ex, -22*s, 1.2*s, 0, 2*math.pi); cr.fill()
        # nose/mouth
        cr.set_source_rgba(0.9, 0.6, 0.7, 1)
        cr.arc(0, -17*s, 1.8*s, 0, 2*math.pi); cr.fill()
        # tail
        wag = math.sin(p.frame * 0.2) * 10*s if p.state == "walk" else (2*s if p.state != "sleep" else 0)
        cr.set_source_rgba(*skin)
        cr.set_line_width(4*s); cr.set_line_cap(1)
        cr.move_to(-20*s, 6*s)
        cr.curve_to(-35*s, 0, -40*s + wag, -10*s, -32*s + wag, -20*s)
        cr.stroke()
        # legs
        leg = math.sin(p.frame * 0.25) * 5*s if p.state == "walk" else 0
        cr.set_line_width(4*s)
        for i, dx in enumerate([-12*s, -4*s, 4*s, 12*s]):
            phase = leg if i % 2 == 0 else -leg
            cr.move_to(dx, 18*s); cr.line_to(dx + phase*0.2, 36*s); cr.stroke()

    def draw_goose(self, cr, p, s):
        white = (0.95, 0.95, 0.93, 1)
        orange = (0.95, 0.6, 0.2, 1)
        # body
        cr.set_source_rgba(*white)
        cr.arc(0, 2*s, 22*s, 0, 2*math.pi); cr.fill()
        # neck
        cr.set_line_width(10*s); cr.set_line_cap(1)
        cr.move_to(10*s, -8*s); cr.curve_to(18*s, -25*s, 18*s, -40*s, 14*s, -48*s); cr.stroke()
        # head
        cr.arc(14*s, -52*s, 8*s, 0, 2*math.pi); cr.fill()
        # beak
        cr.set_source_rgba(*orange)
        cr.move_to(20*s, -54*s); cr.line_to(34*s, -50*s); cr.line_to(20*s, -46*s); cr.close_path(); cr.fill()
        # eye
        cr.set_source_rgba(0.1,0.1,0.1,1)
        if p.state == "sleep":
            cr.set_line_width(1.5*s)
            cr.move_to(12*s, -54*s); cr.line_to(16*s, -54*s); cr.stroke()
        else:
            cr.arc(14*s, -54*s, 1.8*s, 0, 2*math.pi); cr.fill()
        # legs
        leg = math.sin(p.frame * 0.25) * 5*s if p.state == "walk" else 0
        cr.set_source_rgba(*orange)
        cr.set_line_width(3*s)
        for i, dx in enumerate([-6*s, 6*s]):
            phase = leg if i == 0 else -leg
            cr.move_to(dx, 20*s); cr.line_to(dx + phase*0.2, 38*s); cr.stroke()
            # foot
            cr.move_to(dx + phase*0.2 - 4*s, 38*s); cr.line_to(dx + phase*0.2 + 4*s, 38*s); cr.stroke()
        # wing
        cr.set_source_rgba(0.88, 0.88, 0.86, 1)
        cr.arc(-6*s, 0, 12*s, 0.2, math.pi-0.2); cr.fill()

    def _round_rect(self, cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x+w-r, y+r, r, -math.pi/2, 0)
        cr.arc(x+w-r, y+h-r, r, 0, math.pi/2)
        cr.arc(x+r, y+h-r, r, math.pi/2, math.pi)
        cr.arc(x+r, y+r, r, math.pi, 3*math.pi/2)
        cr.close_path()

    def _hex_rgba(self, hexcol):
        h = hexcol.lstrip('#')
        if len(h) == 6:
            r,g,b = int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)
            return (r/255, g/255, b/255, 1.0)
        return (0.5,0.5,0.5,1.0)


class PetsApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        cfg = load_cfg()
        if not cfg.get("enabled", True):
            self.quit()
            return
        if not any(cfg.get("pets", {}).values()):
            # nothing to show
            pass
        win = PetWindow(self, cfg)
        win.present()


def main():
    # optional: respect config
    app = PetsApp()
    app.run(None)


if __name__ == "__main__":
    main()
