"""Fisch wiki overlay.  SHIFT+F: show/hide.  ESC: hide.  CTRL+SHIFT+Q: quit.
Install:  pip install pywebview keyboard pillow
Run:      python fisch_overlay.py
"""
import base64
import ctypes
import io
import json
import sys
import threading
from ctypes import wintypes
from urllib.parse import quote

import keyboard
import webview
from PIL import ImageFilter, ImageGrab

HOTKEY = "shift+f"
TITLE = "Fisch It"
SITE = "https://fischipedia.org"
WIDTH, BAR, OPEN = 540, 56, 460

user32 = ctypes.windll.user32
visible, pending, game = False, False, None
user32.SetProcessDPIAware()

UI = r"""<!doctype html><meta charset="utf-8"><style>
*{box-sizing:border-box} html{background:#1c1e24} html,body{margin:0;height:100%;overflow:hidden;color:#fff;font:15px/1.6 'Segoe UI Variable Text','Segoe UI',sans-serif}
#bg{position:fixed;left:0;top:0;width:540px;height:460px}
#bg{z-index:-2;width:100%;height:100%;object-fit:cover;object-position:top}
body::before{content:"";position:fixed;inset:0;z-index:-1;background:linear-gradient(160deg,rgba(50,55,70,.55),rgba(14,16,22,.70) 45%,rgba(14,16,22,.74))}
body::after{content:"";position:fixed;inset:0;border-radius:8px;pointer-events:none;box-shadow:inset 0 0 0 1px rgba(255,255,255,.18),inset 0 1px 1px rgba(255,255,255,.45),inset 0 -8px 18px rgba(255,255,255,.05)}
input{width:100%;height:56px;padding:0 22px 2px 52px;border:0;outline:0;color:#fff;font:400 19px 'Segoe UI Variable Display','Segoe UI',sans-serif;
background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='20' height='20' fill='none' stroke='%23c9ccd6' stroke-width='2' stroke-linecap='round'%3E%3Ccircle cx='8.5' cy='8.5' r='6.5'/%3E%3Cpath d='M13.5 13.5 18 18'/%3E%3C/svg%3E") 20px center no-repeat}
input::placeholder{color:rgba(255,255,255,.5)}
#out{height:calc(100% - 56px);overflow:auto;padding:8px 12px 16px;border-top:1px solid rgba(255,255,255,.12);text-shadow:0 1px 2px rgba(0,0,0,.35)}
#out>:not(.s){margin-left:10px;margin-right:10px}
h1{font-size:21px;font-weight:600;letter-spacing:-.01em;margin-top:8px;margin-bottom:8px}
h2,h3,h4{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:rgba(255,255,255,.6);margin-top:16px;margin-bottom:6px}
ul,ol{padding-left:20px} li{margin:6px 0} li::marker{color:rgba(255,255,255,.45)}
a{color:#8fd0ff;text-decoration:none;cursor:pointer} a:hover{text-decoration:underline}
table{border-collapse:collapse;max-width:calc(100% - 20px)} td,th{border-bottom:1px solid rgba(255,255,255,.12);padding:6px 10px;text-align:left}
.s{padding:8px 14px;border-radius:12px;cursor:pointer}
.s.on{background:rgba(255,255,255,.16);box-shadow:inset 0 1px 0 rgba(255,255,255,.22)}
::-webkit-scrollbar{width:6px} ::-webkit-scrollbar-thumb{background:rgba(255,255,255,.22);border-radius:3px}
</style><img id="bg" alt=""><input id="q" placeholder="Search Fisch wiki..." autocomplete="off" spellcheck="false"><div id="out"></div>
<script>
const q = document.getElementById('q'), out = document.getElementById('out');
let items = [], sel = 0, timer, hist = [];
function remember() { hist.push({value: q.value, nodes: [...out.childNodes], items, sel}); }
function back() {
  const view = hist.pop();
  pywebview.api.cancel();
  q.value = view.value; items = view.items; sel = view.sel;
  out.replaceChildren(...view.nodes);
  if (items.length) mark(); else if (!view.nodes.length) q.oninput();
}
function reset() { clearTimeout(timer); items = []; out.innerHTML = ''; }
function go(text) { remember(); reset(); q.value = text; out.textContent = 'Searching...'; pywebview.api.search(text); }
function mark() {
  [...out.children].forEach((d, i) => d.classList.toggle('on', i === sel));
  out.children[sel]?.scrollIntoView({block: 'nearest'});
}
q.oninput = () => {
  hist = [];
  reset();
  const term = q.value.trim();
  if (!term) return pywebview.api.collapse();
  timer = setTimeout(() => pywebview.api.suggest(term), 200);
};
function suggestions(term, titles) {
  if (term !== q.value.trim() || out.textContent === 'Searching...') return;
  items = titles; sel = 0; out.innerHTML = '';
  for (const t of titles) {
    const d = document.createElement('div');
    d.className = 's'; d.textContent = t; d.onclick = () => go(t);
    out.append(d);
  }
  if (!titles.length) out.textContent = 'No matches.';
  mark();
}
q.onkeydown = e => {
  if (e.key === 'ArrowLeft' && hist.length && !items.length) {
    e.preventDefault();
    back();
  } else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && items.length) {
    e.preventDefault();
    sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    mark();
  } else if (e.key === 'Enter' && q.value.trim()) go(items[sel] || q.value.trim());
};
document.onkeydown = e => { if (e.key === 'Escape') pywebview.api.hide(); };
out.onclick = e => { const a = e.target.closest('a'); if (a) { e.preventDefault(); remember(); items = []; out.textContent = 'Loading...'; pywebview.api.open(a.href); } };
function render(html) { items = []; out.innerHTML = html; out.scrollTop = 0; }
</script>"""

# Runs inside the wiki page, so the request comes from the real browser.
SUGGEST = r"""(async term => {
  const get = async query => {
    for (const path of ['/api.php', '/w/api.php']) {
      try {
        const r = await fetch(path + '?format=json&' + query);
        if (r.ok) return await r.json();
      } catch (e) {}
    }
    return null;
  };
  const t = encodeURIComponent(term);
  const [a, b] = await Promise.all([
    get('action=opensearch&limit=10&search=' + t),
    get('action=query&list=search&srlimit=15&srsearch=' + t)]);
  const titles = [...new Set([...(a?.[1] || []), ...(b?.query?.search || []).map(x => x.title)])];
  window.pywebview.api.suggestions(term, a || b ? titles.slice(0, 20) : null);
})"""

# Reads the hidden wiki page and returns clean HTML (null if it is not a wiki result yet).
EXTRACT = r"""(() => {
  const esc = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
  const ok = ['P','UL','OL','LI','B','STRONG','I','EM','TABLE','TBODY','THEAD','TR','TD','TH','H2','H3','H4','BR','A'];
  // Copy the wiki's special colors and gradients, but not its normal text/link colors.
  const root = document.querySelector('#mw-content-text') || document.body;
  const probe = root.appendChild(document.createElement('a'));
  probe.href = '/x';
  const plain = [getComputedStyle(root).color, getComputedStyle(probe).color];
  probe.remove();
  // Mix dark colors with white until they are bright enough to read on the dark glass.
  const lift = css => css.replace(/rgba?\(([^)]*)\)/g, (_, v) => {
    const rgb = v.split(/[ ,\/]+/).slice(0, 3).map(Number);
    const light = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2];
    const mix = Math.max(0, (175 - light) / (255 - light || 1));
    return `rgb(${rgb.map(x => Math.round(x + (255 - x) * mix)).join(',')})`;
  });
  const paint = n => {
    const c = getComputedStyle(n);
    if (c.backgroundImage.includes('gradient') && (c.webkitBackgroundClip === 'text' || c.backgroundClip === 'text'))
      return `background-image:${lift(c.backgroundImage)};-webkit-background-clip:text;-webkit-text-fill-color:transparent;text-shadow:none`;
    if (plain.includes(c.color)) return '';
    return n.tagName === 'A' || c.color !== getComputedStyle(n.parentElement).color ? `color:${lift(c.color)}` : '';
  };
  const clean = n => {
    if (n.nodeType === 3) return esc(n.textContent);
    if (n.nodeType !== 1 || n.matches('script,style,sup,.mw-editsection')) return '';
    if (n.tagName === 'IMG') return +(n.getAttribute('width') || n.width) <= 48
      ? `<img src="${esc(n.src)}" style="height:1.3em;vertical-align:middle" onerror="this.remove()">` : '';
    const inner = [...n.childNodes].map(clean).join(''), t = n.tagName;
    const css = paint(n), style = css ? ` style="${esc(css)}"` : '';
    if (!ok.includes(t)) return css ? `<span${style}>${inner}</span>` : inner;
    const href = t === 'A' && n.href ? ` href="${esc(n.href)}"` : '';
    return `<${t}${href}${style}>${inner}</${t}>`;
  };
  const results = document.querySelectorAll('.mw-search-result-heading a');
  if (results.length) return '<h1>Did you mean</h1><ul>' + [...results].slice(0,8).map(a => `<li>${clean(a)}</li>`).join('') + '</ul>';
  if (document.querySelector('.mw-search-nonefound, .mw-search-createlink')) return '<p>Nothing found.</p>';
  const body = document.querySelector('#mw-content-text .mw-parser-output');
  if (!body) return null;
  const kids = [...body.children];
  const head = n => n.matches('h2,h3,h4') ? n : n.matches('.mw-heading') ? n.querySelector('h2,h3,h4') : null;
  let pick = [];
  const s = kids.findIndex(n => head(n) && /obtain|how to get|location|source/i.test(n.textContent));
  if (s >= 0) {
    for (const n of kids.slice(s + 1)) {
      if (head(n) && head(n).tagName <= head(kids[s]).tagName) break;
      pick.push(n);
    }
  } else {
    const i = kids.findIndex(n => n.matches('p') && /obtain/i.test(n.textContent));
    if (i >= 0) {
      pick = [kids[i]];
      for (const n of kids.slice(i + 1)) { if (!n.matches('ul,ol,table')) break; pick.push(n); }
    }
  }
  if (!pick.length) pick = kids.filter(n => n.matches('p,ul')).slice(0, 5);
  const title = document.querySelector('#firstHeading');
  const name = title ? title.textContent.trim() : '';
  const tint = [...body.querySelectorAll('span,b,a,strong')]
    .filter(n => n.textContent.trim() === name).map(paint).find(Boolean) || '';
  return `<h1><span style="${esc(tint)}">${esc(name)}</span></h1>` + pick.map(clean).join('');
})()"""


def backdrop():
    scale = user32.GetDpiForSystem() / 96
    w, h = int(WIDTH * scale), int(OPEN * scale)
    left = (user32.GetSystemMetrics(0) - w) // 2
    img = ImageGrab.grab(bbox=(left, 40, left + w, 40 + h)).convert("RGB")
    blurred = img.resize((WIDTH, OPEN)).filter(ImageFilter.GaussianBlur(18))

    def uri(picture):
        buf = io.BytesIO()
        picture.save(buf, "JPEG", quality=92)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    return uri(blurred)


def shape(height):
    """Resize, round and center the window."""
    ui.resize(WIDTH, height)
    def place():
        hwnd = user32.FindWindowW(None, TITLE)
        # Windows 11 rounded corners (DWMWA_WINDOW_CORNER_PREFERENCE = round)
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(pref), 4)
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        left = (user32.GetSystemMetrics(0) - (r.right - r.left)) // 2
        user32.SetWindowPos(hwnd, 0, left, 40, 0, 0, 0x0001 | 0x0004 | 0x0010)  # move only
    threading.Timer(0.08, place).start()


class Api:
    def search(self, text):
        self.open(f"{SITE}/index.php?go=Go&search={quote(text)}")

    def suggest(self, term):
        shape(OPEN)
        wiki.evaluate_js(f"{SUGGEST}({json.dumps(term)})")

    def suggestions(self, term, titles):
        if titles is None:
            ui.evaluate_js("render('No suggestions. Press Enter to search.')")
        else:
            ui.evaluate_js(f"suggestions({json.dumps(term)}, {json.dumps(titles)})")

    def cancel(self):
        global pending
        pending = False
        wiki.hide()

    def collapse(self):
        shape(BAR)

    def open(self, url):
        global pending
        if not url.startswith(SITE):
            return
        pending = True
        shape(OPEN)
        wiki.load_url(url)

    def hide(self):
        global visible
        ui.hide()
        wiki.hide()
        visible = False
        user32.SetForegroundWindow(game)


def toggle():
    global visible, game
    if visible:
        return Api().hide()
    game = user32.GetForegroundWindow()
    blurred = backdrop()
    ui.evaluate_js(f"document.getElementById('bg').src='{blurred}'")
    ui.show()
    visible = True
    shape(BAR)
    user32.keybd_event(0x12, 0, 0, 0)  # ALT tap lets Windows give us focus
    user32.SetForegroundWindow(user32.FindWindowW(None, TITLE))
    user32.keybd_event(0x12, 0, 2, 0)
    ui.evaluate_js("q.value=''; hist = []; reset(); q.focus();")


def on_wiki_loaded():
    global pending
    if not pending:
        return
    html = wiki.evaluate_js(EXTRACT)
    if html:
        pending = False
        wiki.hide()
        ui.evaluate_js(f"render({json.dumps(html)})")
    else:  # probably the wiki's human check: let the player see it
        wiki.show()
        ui.evaluate_js("render('Finish the check in the wiki window.')")


ui = webview.create_window(TITLE, html=UI, js_api=Api(), width=WIDTH, height=BAR,
                           min_size=(40, 40), frameless=True, on_top=True, hidden=True,
                           background_color="#15171c")
wiki = webview.create_window("Wiki check", SITE + "/wiki/Fisch_Wiki", js_api=Api(), hidden=True, on_top=True)
wiki.events.loaded += on_wiki_loaded
import app
app.run(sys.modules[__name__])
