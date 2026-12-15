#!/usr/bin/env python3
"""
Native messaging host for the "YT Downloader" browser extension (Firefox + Chromium).

The browser starts this program and talks to it over stdin/stdout using the
native messaging protocol (4-byte little-endian length + UTF-8 JSON).
All the real work is done by the ytdlx package (yt-dlp + ffmpeg).

Commands (field "cmd"):
  ping      -> versions of python / yt-dlp / ffmpeg / JS runtime
  formats   -> title, thumbnail, ready-made video/audio presets, raw format list
  download  -> streams {"type": "progress"|"status"|"done"|"error"} messages
               kind: video | audio | raw | thumbnail | subs   (YouTube panel)
                     hls    .m3u8 playlist -> MP4 (yt-dlp + ffmpeg)
                     file   one .mp4 / .ts URL (.ts optionally remuxed to MP4)
                     tsjoin many .ts segment URLs joined -> .ts / MP4
  pickFolder -> native "choose folder" dialog -> {"path"} or {"cancelled": true}
  update    -> pip install -U yt-dlp[default] (inside this host's venv)
  reveal    -> open the folder containing a downloaded file
"""
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import threading
import traceback

# Everything yt-dlp or any library prints must NOT go to stdout, because
# stdout is the binary message channel to Firefox.
_OUT = sys.stdout.buffer
sys.stdout = sys.stderr
_LOCK = threading.Lock()

HOST_VERSION = "1.3.0"
HERE = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------------------
# PATH fix-up: Firefox launched from a GUI (esp. macOS) has a minimal PATH,
# so ffmpeg / deno installed by Homebrew etc. would not be found.
# --------------------------------------------------------------------------
def _augment_path():
    home = os.path.expanduser("~")
    extra = [
        "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
        "/snap/bin", "/opt/local/bin",
        os.path.join(home, ".deno", "bin"),
        os.path.join(home, ".local", "bin"),
        os.path.join(home, ".bun", "bin"),
        os.path.join(HERE, "bin"),
    ]
    if os.name == "nt":
        la = os.environ.get("LOCALAPPDATA", "")
        extra = [
            os.path.join(HERE, "bin"),
            os.path.join(home, ".deno", "bin"),
            os.path.join(la, "Microsoft", "WinGet", "Links"),
            os.path.join(home, "scoop", "shims"),
            r"C:\ProgramData\chocolatey\bin",
            r"C:\ffmpeg\bin",
        ]
    cur = os.environ.get("PATH", "").split(os.pathsep)
    for p in extra:
        if p and os.path.isdir(p) and p not in cur:
            cur.append(p)
    os.environ["PATH"] = os.pathsep.join(cur)


_augment_path()


# --------------------------------------------------------------------------
# Native messaging I/O
# --------------------------------------------------------------------------
def read_message():
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        return None
    (length,) = struct.unpack("<I", raw_len)
    data = sys.stdin.buffer.read(length)
    return json.loads(data.decode("utf-8"))


def send(obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    with _LOCK:
        _OUT.write(struct.pack("<I", len(data)))
        _OUT.write(data)
        _OUT.flush()


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# The real work lives in the ytdlx package (installed into this host's venv).
# --------------------------------------------------------------------------
try:
    from ytdlx import __version__ as YTDLX_VERSION
    from ytdlx import jobs
    from ytdlx.env import CollectingLogger, default_download_dir, ffmpeg_path, js_runtimes
    from ytdlx.formats import list_formats
    from ytdlx.util import friendly_error
    _IMPORT_ERROR = None
except ImportError as _e:   # reported to the extension by main()
    _IMPORT_ERROR = _e



# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------
def cmd_ping(msg):
    import yt_dlp

    s = msg.get("settings") or {}
    ff = ffmpeg_path(s)
    ffver = None
    if ff:
        try:
            ffver = subprocess.run([ff, "-version"], capture_output=True, text=True, timeout=5).stdout.split("\n")[0]
        except Exception:
            ffver = "found"
    return {
        "ok": True,
        "host": HOST_VERSION,
        "ytdlx": YTDLX_VERSION,
        "python": platform.python_version(),
        "ytdlp": yt_dlp.version.__version__,
        "ffmpeg": ffver,
        "jsRuntimes": list(js_runtimes().keys()),
        "downloadDir": s.get("downloadDir") or default_download_dir(),
    }

def cmd_formats(msg):
    return list_formats(msg["url"], msg.get("settings"), CollectingLogger(echo=log))


def cmd_download(msg):
    jobs.run(msg, msg.get("settings"), send, CollectingLogger(echo=log))



def cmd_pick_folder(msg):
    from ytdlx.picker import choose_folder

    s = msg.get("settings") or {}
    path = choose_folder(msg.get("initial") or s.get("downloadDir") or default_download_dir())
    if not path:
        return {"ok": True, "cancelled": True}
    os.makedirs(path, exist_ok=True)
    return {"ok": True, "path": path}


def cmd_update(msg):
    cmd = [sys.executable, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default]"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    try:
        out = subprocess.run([sys.executable, "-c", "import yt_dlp;print(yt_dlp.version.__version__)"],
                             capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        out = None
    return {"ok": r.returncode == 0, "ytdlp": out, "log": (r.stdout + r.stderr)[-2000:]}


def cmd_reveal(msg):
    path = msg.get("path") or (msg.get("settings") or {}).get("downloadDir") or default_download_dir()
    path = os.path.expanduser(path)
    if os.name == "nt":
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            os.startfile(path if os.path.isdir(path) else os.path.dirname(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path] if os.path.isfile(path) else ["open", path])
    else:
        d = path if os.path.isdir(path) else os.path.dirname(path)
        subprocess.Popen(["xdg-open", d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True}


def main():
    # Watch stdin: if Firefox closes the pipe (tab closed / cancel), exit at once.
    msg = read_message()
    if msg is None:
        return
    cmd = msg.get("cmd")
    if _IMPORT_ERROR is not None:
        send({"type": "error", "ok": False, "error": f"ytdlx is not installed for this Python ({sys.executable}): {_IMPORT_ERROR}",
              "hints": ["Re-run the installer from the native-host folder, then restart the browser."]})
        return
    try:
        if cmd == "download":
            def watchdog():
                try:
                    while True:
                        b = sys.stdin.buffer.read(4)
                        if len(b) < 4:
                            os._exit(0)
                        n = struct.unpack("<I", b)[0]
                        m = json.loads(sys.stdin.buffer.read(n) or b"{}")
                        if m.get("cmd") == "cancel":
                            if jobs.CURRENT_WORKDIR[0]:
                                shutil.rmtree(jobs.CURRENT_WORKDIR[0], ignore_errors=True)
                            send({"type": "cancelled"})
                            os._exit(0)
                except Exception:
                    os._exit(0)

            threading.Thread(target=watchdog, daemon=True).start()
            cmd_download(msg)
        else:
            fn = {"ping": cmd_ping, "formats": cmd_formats, "update": cmd_update, "reveal": cmd_reveal,
                  "pickFolder": cmd_pick_folder}.get(cmd)
            if not fn:
                send({"ok": False, "error": f"unknown command {cmd!r}"})
                return
            send(fn(msg))
    except ImportError as e:
        send({"type": "error", "ok": False, "error": f"yt-dlp / ytdlx is not installed for this Python ({sys.executable}): {e}",
              "hints": ["Re-run the installer from the native-host folder."]})
    except Exception as e:  # noqa
        log(traceback.format_exc())
        m, hints = friendly_error(e, msg.get("kind"))
        send({"type": "error", "ok": False, "error": m, "hints": hints})


if __name__ == "__main__":
    main()
    sys.stderr.flush()
    _OUT.flush()
    os._exit(0)
