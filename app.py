"""Settings, setup, animations, tray, autostart and updates."""
import ctypes, json, os, shutil, subprocess, sys, threading, time, urllib.request, winreg
from ctypes import wintypes
from pathlib import Path

import keyboard, pystray, webview
from PIL import Image, ImageDraw, ImageFilter, ImageGrab
from version import VERSION, REPO

HOME = Path(os.environ["LOCALAPPDATA"]) / "FischIt"
CONFIG, EXE = HOME / "settings.json", HOME / "FischIt.exe"
cfg = {"hotkey": "shift+f", "x": 0.5, "y": 0.03, "opacity": 0.68, "anim": "bounce", "autostart": False, "roblox_only": True,
       "updates": True, "setup_done": False, "schema": 3}
M, run_id, previewing = 40, 0, False
user32 = ctypes.windll.user32
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
core = panel = tray = hook = None
quitting = False


def logo(size):
    img = Image.new("RGBA", (256, 256))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, 248, 248), 60, fill="#14233f")
    d.ellipse((52, 52, 168, 168), outline="#8fd0ff", width=18)
    d.line((154, 154, 204, 204), fill="#8fd0ff", width=22)
    d.ellipse((80, 92, 130, 128), fill="white")              # fish body
    d.polygon([(124, 110), (148, 90), (148, 130)], fill="white")  # tail
    return img.resize((size, size))


def screen():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def layout(height, look=None):
    look = look or cfg
    """Physical x, y, w, h and whether results open upward."""
    k = user32.GetDpiForSystem() / 96
    sw, sh = screen()
    w, h, bar = int(core.WIDTH * k), int(height * k), int(core.BAR * k)
    x = max(0, min(sw - w, int(look["x"] * sw - w / 2)))
    top = max(0, min(sh - bar, int(look["y"] * sh)))
    up = top > sh * 0.55
    return x, (top + bar - h if up else top), w, h, up


def place(x, y, w, h, flat=False):
    """flat: the padded animation window, which must have no shadow, border or rounding."""
    hwnd = user32.FindWindowW(None, core.TITLE)
    for attr, value in ((2, 1 if flat else 0),                          # shadow / frame drawing
                        (33, 1 if flat else 2),                         # corner rounding
                        (34, 0xFFFFFFFE if flat else 0xFFFFFFFF)):      # border color
        v = ctypes.c_uint(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), 4)
    user32.SetWindowPos(hwnd, -1, x, y, w, h, 0x0010)


def shape(height):
    global run_id
    run_id += 1
    clip()
    x, y, w, h, up = layout(height)
    core.ui.evaluate_js(f"document.body.classList.toggle('up',{json.dumps(up)})")
    place(x, y, w, h)


def snapshot(x, y, w, h, blur=20):
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h)).convert("RGB").filter(ImageFilter.GaussianBlur(blur))
    buf = core.io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + core.base64.b64encode(buf.getvalue()).decode()


def backdrop():
    return snapshot(*layout(core.OPEN)[:4])


gdi32 = ctypes.windll.gdi32
gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]


def clip(rect=None, d=0):
    """Show only this rounded part of the bar window. None shows all of it."""
    hwnd = user32.FindWindowW(None, core.TITLE)
    rgn = None
    if rect:
        l, t, r, b = (int(v) for v in rect)
        rgn = gdi32.CreateRoundRectRgn(l, t, r, b, int(d), int(d))
    user32.SetWindowRgn(hwnd, rgn, True)


def animate(kind, me, look):
    x, y, w, h, up = layout(core.BAR, look)
    k = user32.GetDpiForSystem() / 96
    length = {"bounce": 0.42, "expand": 0.55, "slide": 0.3}.get(kind, 0)
    back = lambda t: 1 + 2.7 * (t - 1) ** 3 + 1.7 * (t - 1) ** 2  # overshoots, then settles
    soft = lambda t: 1 - (1 - t) ** 3
    way = 1 if up else -1
    start, intro = time.time(), kind == "expand"
    while length and me == run_id:
        t = min(1, (time.time() - start) / length)
        cw, ch, d, dy = w, h, 16 * k, 0
        if kind == "bounce":
            grow = min(1, 0.4 + 0.6 * soft(min(1, t * 1.8)))
            cw, ch, d = w * grow, h * grow, 16 * k + (1 - grow) * h
            dy = way * (1 - back(t)) * 28 * k
        elif kind == "slide":
            ch, dy = h * soft(min(1, t * 1.6)), way * (1 - back(t)) * 36 * k
        elif t < 0.4:  # a round search icon pops in
            size = h * max(0.05, min(1, back(t / 0.4)))
            cw, ch, d, dy = size, size, size, way * (1 - back(t / 0.4)) * 18 * k
        else:          # then stretches both ways
            if intro:
                core.ui.evaluate_js("document.body.classList.remove('intro')")
                intro = False
            p = soft((t - 0.4) / 0.6)
            cw, d = h + (w - h) * p, h + (16 * k - h) * p
        clip(((w - cw) / 2, (h - ch) / 2, (w + cw) / 2 + 1, (h + ch) / 2 + 1), d)
        place(x, y + int(dy), w, h)
        if t >= 1:
            break
        time.sleep(0.008)
    if intro:
        core.ui.evaluate_js("document.body.classList.remove('intro')")
    if me == run_id:
        clip()
        place(x, y, w, h)


def hidden_start(kind):
    """Before an animation: nothing visible, and the icon centred for the expand style."""
    if kind != "none":
        clip((0, 0, 1, 1))
        core.ui.evaluate_js(f"document.body.classList.toggle('intro', {json.dumps(kind == 'expand')})")


def stop_preview():
    global run_id, previewing
    run_id += 1
    if previewing:
        previewing = False
        core.ui.hide()
        clip()
        core.ui.evaluate_js("document.body.classList.remove('intro')")


def preview(look):
    global run_id, previewing
    run_id += 1
    me, previewing = run_id, True

    def loop():
        core.ui.hide()
        time.sleep(0.12)
        if me != run_id:
            return
        theme()
        x, y, w, h, up = layout(core.BAR, look)
        core.ui.evaluate_js(f"document.body.classList.toggle('up',{json.dumps(up)}); q.value=''; reset(); "
                            f"document.getElementById('bg').src='{snapshot(*layout(core.OPEN, look)[:4])}'")
        place(x, y, w, h)
        hidden_start(look["anim"])
        core.ui.show()
        place(x, y, w, h)
        user32.SetForegroundWindow(user32.FindWindowW(None, "Fisch It Settings"))
        time.sleep(0.1)
        while me == run_id:
            animate(look["anim"], me, look)
            time.sleep(1.5)
            if me == run_id:
                hidden_start(look["anim"])
                time.sleep(0.15)

    threading.Thread(target=loop, daemon=True).start()


def theme():
    css = (f"body::before{{background:linear-gradient(160deg,rgba(60,66,84,{cfg['opacity'] - .15}),rgba(14,16,22,{cfg['opacity']}))}}"
           f"#bg{{left:50%;transform:translateX(-50%);width:{core.WIDTH}px;height:{core.OPEN}px}}"
           "body.up{display:flex;flex-direction:column-reverse} body.up input{flex:none}"
           "body.up #bg{top:auto;bottom:0}"
           "input{transition:background-position .25s ease-out} input::placeholder{transition:color .2s}"
           "body.intro input{background-position:center;caret-color:transparent} body.intro input::placeholder{color:transparent}")
    core.ui.evaluate_js("(document.getElementById('theme')||document.head.appendChild(Object.assign("
                        f"document.createElement('style'),{{id:'theme'}}))).textContent={json.dumps(css)}")


def roblox_running():
    out = subprocess.run('tasklist /FI "IMAGENAME eq RobloxPlayerBeta.exe"', capture_output=True,
                         text=True, creationflags=0x08000000).stdout
    return "RobloxPlayerBeta" in out


def toggle():
    if previewing:
        return
    if core.visible:
        return core.Api().hide()
    if cfg["roblox_only"] and not roblox_running():
        return
    core.game = user32.GetForegroundWindow()
    theme()
    core.ui.evaluate_js(f"document.getElementById('bg').src='{backdrop()}'; q.value=''; hist=[]; reset()")
    shape(core.BAR)
    kind = cfg["anim"]
    me = run_id
    x, y, w, h, _ = layout(core.BAR)
    hidden_start(kind)
    core.ui.show()
    core.visible = True
    place(x, y, w, h)
    user32.keybd_event(0x12, 0, 0, 0)
    user32.SetForegroundWindow(user32.FindWindowW(None, core.TITLE))
    user32.keybd_event(0x12, 0, 2, 0)
    core.ui.evaluate_js("q.focus()")
    if kind != "none":
        time.sleep(0.07)  # let the page paint while still invisible (no black flash)
        animate(kind, me, cfg)


def apply():
    global hook
    if hook:
        keyboard.remove_hotkey(hook)
    try:
        hook = keyboard.add_hotkey(cfg["hotkey"], toggle)
    except ValueError:
        cfg["hotkey"] = "shift+f"
        hook = keyboard.add_hotkey("shift+f", toggle)
    run = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    if cfg["autostart"] and getattr(sys, "frozen", False):
        winreg.SetValueEx(run, "FischIt", 0, winreg.REG_SZ, f'"{sys.executable}"')
    else:
        try:
            winreg.DeleteValue(run, "FischIt")
        except FileNotFoundError:
            pass
    HOME.mkdir(exist_ok=True)
    CONFIG.write_text(json.dumps(cfg))


def show_panel(*_):
    k = user32.GetDpiForSystem() / 96
    sw, sh = screen()
    w, h = int(440 * k), min(int(650 * k), sh - 40)
    x, y = (sw - w) // 2, (sh - h) // 2
    panel.hide()
    time.sleep(0.15)  # so the blur does not capture the old window
    panel.evaluate_js(f"document.body.style.backgroundImage='linear-gradient(160deg,rgba(60,66,84,.62),rgba(14,16,22,.82)),url({snapshot(x, y, w, h)})'")
    panel.show()
    hwnd = user32.FindWindowW(None, "Fisch It Settings")
    pref = ctypes.c_int(2)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(pref), 4)
    user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004)
    user32.SetForegroundWindow(hwnd)
    if core.visible:
        core.Api().hide()
    panel.evaluate_js(f"fill({json.dumps(dict(cfg, version=VERSION))})")
    preview(dict(cfg))


class Settings:
    def close(self):
        stop_preview()
        panel.hide()

    def preview(self, x, y, anim, opacity):
        cfg_now = dict(cfg, x=x, y=y, anim=anim)
        cfg["opacity"] = opacity
        preview(cfg_now)

    def save(self, new):
        new["hotkey"] = new.get("hotkey") or "shift+f"
        cfg.update(new, setup_done=True)
        apply()
        stop_preview()
        panel.hide()

    def drag(self):
        """The bar follows the mouse until the next click."""
        stop_preview()
        panel.hide()
        core.ui.show()
        time.sleep(0.3)
        shape(core.BAR)
        k = user32.GetDpiForSystem() / 96
        pt = wintypes.POINT()
        while not user32.GetAsyncKeyState(1) & 0x8000:
            user32.GetCursorPos(ctypes.byref(pt))
            place(pt.x - int(core.WIDTH * k / 2), pt.y - 20, int(core.WIDTH * k), int(core.BAR * k))
            time.sleep(0.01)
        cfg["x"], cfg["y"] = pt.x / screen()[0], max(0, pt.y - 20) / screen()[1]
        core.ui.hide()
        apply()
        show_panel()
        return [cfg["x"], cfg["y"]]


PAGE = r"""<!doctype html><meta charset="utf-8"><style>
html{background:#14161c} body{margin:0;min-height:100vh;box-sizing:border-box;padding:20px 24px;color:#fff;font:14px 'Segoe UI Variable Text','Segoe UI',sans-serif;background-size:cover}
.pywebview-drag-region{display:flex;justify-content:space-between;align-items:center;cursor:default} h2{margin:0;font-size:21px;font-weight:600} p{color:#ffffff80;margin:2px 0 14px}
label{display:flex;justify-content:space-between;align-items:center;margin:0;padding:8px 2px;border-bottom:1px solid #ffffff14}
input,select,button{font:inherit;color:#fff;background:#ffffff14;border:1px solid #ffffff1f;box-shadow:inset 0 1px 0 #ffffff24;border-radius:12px;padding:6px 12px;outline:0}
button{cursor:pointer;transition:.15s} button:hover{background:#ffffff2b} option{background:#242833}
#x{border-radius:50%;width:30px;height:30px;padding:0} input[type=checkbox]{appearance:none;width:42px;height:24px;padding:0;position:relative;cursor:pointer}
input[type=checkbox]::after{content:"";position:absolute;width:18px;height:18px;left:2px;top:2px;border-radius:50%;background:#fff;transition:.2s}
input[type=checkbox]:checked{background:#30d158} input[type=checkbox]:checked::after{left:20px}
#save{width:100%;margin-top:14px;background:#0a84ff;padding:10px;font-weight:600}
.g{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin:6px 0} .g button.on{background:#0a84ff}</style>
<div class="pywebview-drag-region"><h2 id="t">Settings</h2><button id="x" onclick="pywebview.api.close()">✕</button></div><p id="v"></p>Position<div class="g" id="pos"></div>
<label><span>Move anywhere (click to drop)</span><button id="drag">Place it</button></label>
<label>Keybind<input id="hotkey" value="shift+f" readonly></label>
<label>Animation<select id="anim"><option value="bounce">Elastic bounce</option><option value="expand">Icon expand</option><option value="slide">Slide in</option><option value="none">None</option></select></label>
<label>Glass darkness<input type="range" id="opacity" min="0.4" max="0.95" step="0.01"></label>
<label>Start when PC boots<input type="checkbox" id="autostart"></label>
<label>Only open while Roblox is running<input type="checkbox" id="roblox_only" checked></label>
<label>Update automatically<input type="checkbox" id="updates" checked></label>
<button id="save">Save</button><script>
const $ = id => document.getElementById(id), keys = ['hotkey','anim','opacity'], checks = ['autostart','roblox_only','updates'];
let x, y;
const spots = [['Top left',.17,.03],['Top center',.5,.03],['Top right',.83,.03],['Bottom left',.17,.9],['Bottom center',.5,.9],['Bottom right',.83,.9]];
function mark(){ [...$('pos').children].forEach((b,i)=>b.classList.toggle('on', spots[i][1]===x && spots[i][2]===y)); }
for (const [n,a,b] of spots){ const el=document.createElement('button'); el.textContent=n; el.onclick=()=>{x=a;y=b;mark();send()}; $('pos').append(el); }
$('hotkey').onkeydown = e => { e.preventDefault(); if (['Control','Shift','Alt','Meta','Escape'].includes(e.key)) return;
  e.target.value = [e.ctrlKey&&'ctrl', e.altKey&&'alt', e.shiftKey&&'shift', e.code.replace(/^(Key|Digit)/,'').toLowerCase()].filter(Boolean).join('+'); };
$('drag').onclick = async () => { [x,y] = await pywebview.api.drag(); mark(); };
$('save').onclick = () => { const o={x,y}; keys.forEach(k=>o[k]=$(k).value); o.opacity=+o.opacity; checks.forEach(k=>o[k]=$(k).checked); pywebview.api.save(o); };
function send(){ pywebview.api.preview(x, y, $('anim').value, +$('opacity').value); }
function fill(c){ keys.forEach(k=>$(k).value=c[k]); checks.forEach(k=>$(k).checked=c[k]); x=c.x; y=c.y; mark();
  $('v').textContent='Version '+c.version; if(!c.setup_done){ $('t').textContent='Welcome to Fisch It'; $('save').textContent='Finish setup'; } }
$('anim').onchange = send; $('opacity').onchange = send;
</script>"""


def update(manual=False):
    """Swap in the newest GitHub release, then restart. manual: asked for from the tray."""
    say = lambda text: tray.notify(text, "Fisch It") if manual else None
    if not (REPO and getattr(sys, "frozen", False)):
        return say("Updates only work in the released exe.")
    if not (manual or cfg["updates"]):
        return
    try:
        with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=10) as r:
            rel = json.load(r)
        ver = lambda s: tuple(int(n) for n in s.lstrip("v").split("."))
        if ver(rel["tag_name"]) <= ver(VERSION):
            return say(f"You're up to date (version {VERSION}).")
        asset = next(a for a in rel["assets"] if a["name"] == "FischIt.exe")
        new = HOME / "update.exe"
        urllib.request.urlretrieve(asset["browser_download_url"], new)
        if new.stat().st_size != asset["size"]:
            return say("The download was incomplete. Please try again.")
        say(f"Installing {rel['tag_name']}, restarting...")
        bat = HOME / "update.bat"
        bat.write_text(f'@echo off\n:retry\ntimeout /t 2 >nul\nmove /y "{new}" "{sys.executable}" >nul || goto retry\n'
                       f'start "" "{sys.executable}"\n')
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=0x08000000,
                         env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
        quit_app()
    except Exception:
        say("Couldn't check for updates. Try again in a few minutes.")  # offline, rate limited, etc.


def quit_app(*_):
    global quitting
    quitting = True
    keyboard.unhook_all()
    tray.stop()
    for w in list(webview.windows):
        w.destroy()


def close_settings():
    if not quitting:
        stop_preview()
        panel.hide()
        return False


def started():
    global tray
    apply()
    tray = pystray.Icon("FischIt", logo(64), "Fisch It", pystray.Menu(
        pystray.MenuItem("Settings", show_panel, default=True),
        pystray.MenuItem("Check for updates",
                         lambda *_: threading.Thread(target=update, args=(True,)).start()),
        pystray.MenuItem("Quit", quit_app)))
    tray.run_detached()
    if not cfg["setup_done"]:
        show_panel()
    update()


def run(module):
    global core, panel
    ctypes.windll.winmm.timeBeginPeriod(1)  # smooth 8 ms animation frames
    core = module
    # first launch of a downloaded exe: install to a stable folder
    if getattr(sys, "frozen", False) and Path(sys.executable).resolve() != EXE.resolve():
        HOME.mkdir(exist_ok=True)
        try:
            shutil.copy2(sys.executable, EXE)
        except OSError:
            pass  # already installed and running
        subprocess.Popen([str(EXE)], env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
        os._exit(0)
    ctypes.windll.kernel32.CreateMutexW(None, False, "FischItSingle")
    if ctypes.windll.kernel32.GetLastError() == 183:
        os._exit(0)
    if CONFIG.exists():
        try:
            saved = json.loads(CONFIG.read_text())
            if saved.get("schema") != 3:
                for key in ("hotkey", "updates", "roblox_only", "schema"):
                    saved.pop(key, None)
            cfg.update(saved)
        except ValueError:
            pass
    core.shape, core.toggle = shape, toggle
    panel = webview.create_window("Fisch It Settings", html=PAGE.replace("</script>", f"fill({json.dumps(dict(cfg, version=VERSION))});</script>"),
                                  js_api=Settings(),
                                  width=440, height=650, hidden=True,
                                  frameless=True, easy_drag=False, background_color="#14161c")
    panel.events.closing += close_settings
    webview.start(started, private_mode=False)
