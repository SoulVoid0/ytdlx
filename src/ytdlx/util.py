import os
import re
import subprocess

from .env import no_window

RESERVED = ("CON", "PRN", "AUX", "NUL", "COM1", "LPT1")
SAFE_HEADERS = {"referer", "origin", "cookie", "user-agent", "authorization"}


def safe_name(title, fallback="video"):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title or "")
    t = re.sub(r"\s+", " ", t).strip(" .")[:150].strip(" .")
    if not t or t.split(".")[0].upper() in RESERVED:
        t = fallback
    return t


def unique_base(outdir, base, ext):
    cand, n = base, 2
    while os.path.exists(os.path.join(outdir, cand + "." + ext)):
        cand, n = f"{base} ({n})", n + 1
    return cand


def clean_headers(h):
    return {k: v for k, v in (h or {}).items() if isinstance(k, str) and k.lower() in SAFE_HEADERS and isinstance(v, str)}


def remux_to_mp4(ff, src, dst):
    """Lossless .ts -> .mp4 (stream copy)."""
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-fflags", "+genpts", "-i", src,
           "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-movflags", "+faststart", dst]
    r = subprocess.run(cmd, capture_output=True, text=True, **no_window())
    if r.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) == 0:
        return False, (r.stderr or "").strip()[-600:]
    return True, ""


def looks_like_html(path):
    try:
        with open(path, "rb") as f:
            head = f.read(512).lstrip().lower()
        return head.startswith((b"<!doctype html", b"<html", b"<?xml", b"{"))
    except Exception:
        return False


def friendly_error(e, kind=None):
    """Strip yt-dlp boilerplate from an error and add hints. Returns (message, hints)."""
    m = re.sub(r";?\s*please report this issue on.*$", "", str(e), flags=re.S).strip()
    m = re.sub(r"^ERROR:\s*", "", m)
    hints = []
    low = m.lower()
    if "sign in to confirm" in low or "bot" in low:
        hints.append("YouTube wants a signed-in session: enable 'Use Firefox cookies' in the extension options (CLI: --cookies firefox).")
    if "age" in low and "restrict" in low:
        hints.append("Age-restricted: enable 'Use Firefox cookies' (CLI: --cookies firefox). You must be signed in.")
    if "ffmpeg" in low:
        hints.append("ffmpeg is missing or not found. Install it, or set its path in the options.")
    if "n challenge" in low or "javascript runtime" in low or "js runtime" in low or "ejs" in low:
        hints.append("yt-dlp needs a JavaScript runtime (Deno recommended). Install Deno.")
    if "proxy" in low or "connection" in low or "getaddrinfo" in low:
        hints.append("Network problem: check your internet connection / proxy setting.")
    if "http error 403" in low or "unable to extract" in low or "nsig" in low or "signature" in low:
        hints.append("YouTube probably changed something. Update yt-dlp ('Update yt-dlp' in the panel, or: ytdlx --update) and try again.")
    if kind in ("hls", "file", "tsjoin"):
        hints = [x for x in hints if "YouTube" not in x]
        if any(c in low for c in ("403", "401", "410", "404", "expired")):
            hints.append("The site refused the link (it expires or is tied to your session). Reload the page, play the video again, and use the new link.")
        if "drm" in low or "widevine" in low or "sample-aes" in low:
            hints.append("This stream is DRM-protected; it cannot be downloaded.")
    return m, hints
