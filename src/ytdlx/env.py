"""Environment detection and base yt-dlp options shared by the CLI and the native host."""
import os
import shutil
import subprocess
import sys


def augment_path(extra_dirs=()):
    """GUI-launched programs (Firefox on macOS especially) get a minimal PATH,
    so add the usual install locations of ffmpeg / deno / node."""
    home = os.path.expanduser("~")
    if os.name == "nt":
        la = os.environ.get("LOCALAPPDATA", "")
        extra = [
            *extra_dirs,
            os.path.join(home, ".deno", "bin"),
            os.path.join(la, "Microsoft", "WinGet", "Links"),
            os.path.join(home, "scoop", "shims"),
            r"C:\ProgramData\chocolatey\bin",
            r"C:\ffmpeg\bin",
        ]
    else:
        extra = [
            "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
            "/snap/bin", "/opt/local/bin",
            os.path.join(home, ".deno", "bin"),
            os.path.join(home, ".local", "bin"),
            os.path.join(home, ".bun", "bin"),
            *extra_dirs,
        ]
    cur = os.environ.get("PATH", "").split(os.pathsep)
    for p in extra:
        if p and os.path.isdir(p) and p not in cur:
            cur.append(p)
    os.environ["PATH"] = os.pathsep.join(cur)


def ffmpeg_path(settings=None):
    p = (settings or {}).get("ffmpegPath") or ""
    if p and os.path.exists(p):
        return p
    return shutil.which("ffmpeg")


def js_runtimes():
    found = {}
    for rt in ("deno", "node", "bun"):
        exe = shutil.which(rt)
        if exe:
            found[rt] = {"path": exe}
    return found


def default_download_dir():
    home = os.path.expanduser("~")
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
            ) as k:
                return winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
        except Exception:
            pass
    if sys.platform.startswith("linux"):
        try:
            out = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3)
            d = out.stdout.strip()
            if d and os.path.isdir(d) and d != home:
                return d
        except Exception:
            pass
    return os.path.join(home, "Downloads")


def no_window():
    return {"creationflags": 0x08000000} if os.name == "nt" else {}   # CREATE_NO_WINDOW


class CollectingLogger:
    """yt-dlp logger that keeps warnings and sends text to a callback (default: stderr)."""

    def __init__(self, echo=None, verbose=False, show_errors=True):
        self.warnings = []
        self.show_errors = show_errors
        self.echo = echo or (lambda s: print(s, file=sys.stderr, flush=True))
        self.verbose = verbose

    def debug(self, msg):
        if self.verbose:
            self.echo(msg)

    def info(self, msg):
        if self.verbose:
            self.echo(msg)

    def warning(self, msg):
        self.warnings.append(str(msg))
        self.echo("WARNING: " + str(msg))

    def error(self, msg):
        if self.show_errors:
            self.echo(str(msg))


def base_opts(settings=None, logger=None):
    """Options every yt-dlp call starts from. `settings` uses the extension's keys:
    ffmpegPath, useCookies, cookieBrowser, proxy."""
    settings = settings or {}
    opts = {
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "noplaylist": True,
        "logger": logger or CollectingLogger(),
        "color": "no_color",
        # If the bundled yt-dlp-ejs scripts are outdated, allow fetching them from GitHub
        "remote_components": ["ejs:github"],
    }
    rts = js_runtimes()
    if rts:
        opts["js_runtimes"] = rts
    ff = ffmpeg_path(settings)
    if ff:
        opts["ffmpeg_location"] = ff
    if settings.get("useCookies"):
        opts["cookiesfrombrowser"] = (settings.get("cookieBrowser") or "firefox",)
    if settings.get("proxy"):
        opts["proxy"] = settings["proxy"]
    return opts
