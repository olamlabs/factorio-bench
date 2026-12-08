import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT)


def require(condition, message):
    if not condition:
        raise RuntimeError(f"Display pin failed: {message}")


width, height = map(int, sys.argv[1:3])
log_path, proof_dir = map(Path, sys.argv[3:5])
proof_dir.mkdir(parents=True, exist_ok=True)
windows = command("xdotool", "search", "--onlyvisible", "--class", "^factorio$").split()
require(len(windows) == 1, f"expected one visible Factorio window, got {windows}")
window = windows[0]
command("setxkbmap", "-layout", "us")
command("xset", "r", "off")
command("xdotool", "windowmove", window, "0", "0", "windowsize", window, str(width), str(height), "windowfocus", "--sync", window)


class CursorImage(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short),
                ("width", ctypes.c_ushort), ("height", ctypes.c_ushort),
                ("xhot", ctypes.c_ushort), ("yhot", ctypes.c_ushort),
                ("serial", ctypes.c_ulong), ("pixels", ctypes.POINTER(ctypes.c_ulong)),
                ("atom", ctypes.c_ulong), ("name", ctypes.c_char_p)]


x11 = ctypes.CDLL("libX11.so.6")
xfixes = ctypes.CDLL("libXfixes.so.3")
x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
x11.XOpenDisplay.restype = ctypes.c_void_p
display = x11.XOpenDisplay(os.environ["DISPLAY"].encode())
require(display, "cannot open X display")
x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
x11.XDefaultRootWindow.restype = ctypes.c_ulong
x11.XCreateFontCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
x11.XCreateFontCursor.restype = ctypes.c_ulong
x11.XDefineCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
x11.XFree.argtypes = [ctypes.c_void_p]
x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
xfixes.XFixesSetCursorName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
xfixes.XFixesGetCursorImage.argtypes = [ctypes.c_void_p]
xfixes.XFixesGetCursorImage.restype = ctypes.POINTER(CursorImage)
cursor = x11.XCreateFontCursor(display, 68)
xfixes.XFixesSetCursorName(display, cursor, b"left_ptr")
x11.XDefineCursor(display, x11.XDefaultRootWindow(display), cursor)
x11.XDefineCursor(display, int(window), cursor)
x11.XSync(display, 0)
command("xdotool", "mousemove", "--sync", "0", "0")
image = xfixes.XFixesGetCursorImage(display)
require(bool(image), "XFixes returned no cursor")
current = image.contents
require(current.name == b"left_ptr", f"cursor is {current.name!r}, expected left_ptr")
require((current.x, current.y) == (0, 0), "cursor is not at (0,0)")
cursor_proof = {"name": current.name.decode(), "x": current.x, "y": current.y,
                "width": current.width, "height": current.height,
                "hotspot": [current.xhot, current.yhot],
                "sha256": hashlib.sha256(b"".join((int(current.pixels[i]) & 0xffffffff).to_bytes(4, "little") for i in range(current.width * current.height))).hexdigest()}
x11.XFree(image)
x11.XCloseDisplay(display)

readbacks = {"xdpyinfo": command("xdpyinfo"), "xset": command("xset", "q"),
             "keymap": command("setxkbmap", "-query"),
             "xwininfo": command("xwininfo", "-id", window),
             "geometry": command("xdotool", "getwindowgeometry", "--shell", window),
             "focus": command("xdotool", "getwindowfocus")}
for name, value in readbacks.items():
    (proof_dir / f"{name}.txt").write_text(value)
require(re.search(rf"dimensions:\s+{width}x{height} pixels", readbacks["xdpyinfo"]), "X screen dimensions differ")
require(re.search(r"resolution:\s+96x96 dots per inch", readbacks["xdpyinfo"]), "X DPI is not 96x96")
require(re.search(r"auto repeat:\s+off", readbacks["xset"]), "keyboard repeat is enabled")
require(re.search(r"timeout:\s+0\s+cycle:", readbacks["xset"]), "screen saver is enabled")
require(re.search(r"layout:\s+us\s*$", readbacks["keymap"], re.M), "keyboard layout is not us")
geometry = dict(line.split("=", 1) for line in readbacks["geometry"].splitlines())
require([int(geometry[key]) for key in ("X", "Y", "WIDTH", "HEIGHT")] == [0, 0, width, height], "window geometry differs")
require(re.search(r"Depth:\s+24", readbacks["xwininfo"]), "window depth is not 24")
require(readbacks["focus"].strip() == window, "Factorio lacks X input focus")
pid = command("xdotool", "getwindowpid", window).strip()
environ = dict(entry.split(b"=", 1) for entry in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in entry)
require(environ.get(b"LANG") == b"C.UTF-8" and environ.get(b"LC_ALL") == b"C.UTF-8", "game locale is not C.UTF-8")
log = log_path.read_text()
require(re.search(r"Factorio 2\.0\.77 \(", log), "native game version is not 2.0.77")
options = next((line for line in log.splitlines() if "Display options:" in line), "")
require("[FullScreen: false]" in options and "[VSync: false]" in options, f"native fullscreen/vsync differs: {options}")
require("[UIScale: manual-pixels (100.0%)]" in options, f"native UI scale differs: {options}")
require("[Native DPI: true]" in options and "[Lang: en]" in options, f"native resolution/language differs: {options}")
require("Video driver: x11" in log, "game is not using X11")
(proof_dir / "display.json").write_text(json.dumps({"window": int(window), "game_pid": int(pid), "width": width, "height": height, "cursor": cursor_proof, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "native_options": options}, indent=2) + "\n")
print(f"Display pins verified: {proof_dir}")
