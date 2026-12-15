"""The download engine. A *job* is a dict with the same fields the Firefox extension
sends to the native host, so the CLI and the extension share one code path.

job fields:
  url, kind                 kind: video | audio | raw | thumbnail | subs | hls | file | tsjoin
  format, container         yt-dlp format selector; mp4 | webm | mkv | ts
  codec, quality            audio conversion (mp3/m4a/opus/flac/wav/aac/vorbis), kbps or VBR level
  height                    hls: max height
  headers                   Referer / Origin / Cookie / User-Agent / Authorization
  urls                      tsjoin: segment URLs in order
  title, srcExt             direct/hls: file name, source extension
  start, end                clip range ("1:30", "90", ...)
  subtitles, subFormat      list of languages, srt/vtt/ass/lrc
  embedThumbnail, embedMetadata
  playlist                  CLI only: allow whole playlists
  extraOpts                 CLI only: raw yt-dlp options merged last

settings (extension's option names): downloadDir, filenameTemplate, ffmpegPath,
  useCookies, cookieBrowser, proxy

emit(dict) receives {"type": "progress"|"done", ...} messages.
"""
import os
import shutil
import tempfile
import time

from .env import CollectingLogger, base_opts, default_download_dir, ffmpeg_path
from .util import clean_headers, looks_like_html, remux_to_mp4, safe_name, unique_base

# Temp folder of the running download; the host deletes it on cancel.
CURRENT_WORKDIR = [None]


def _outdir(settings):
    d = os.path.expanduser((settings or {}).get("downloadDir") or default_download_dir())
    os.makedirs(d, exist_ok=True)
    return d


def run(job, settings=None, emit=None, logger=None):
    emit = emit or (lambda m: None)
    if job.get("kind") in ("file", "tsjoin"):
        return run_direct(job, settings, emit)
    return run_ytdlp(job, settings, emit, logger)


# --------------------------------------------------------------------------
# yt-dlp jobs
# --------------------------------------------------------------------------
def build_opts(job, settings, outdir, workdir, logger=None):
    s = settings or {}
    kind = job.get("kind")
    template = s.get("filenameTemplate") or "%(title)s [%(id)s].%(ext)s"
    if kind == "hls" and job.get("title"):
        # Generic HLS has no useful title: name the file after the web page
        base = unique_base(outdir, safe_name(job.get("title")), "mp4")
        template = base.replace("%", "%%") + ".%(ext)s"
    elif kind == "hls":
        template = "%(title)s.%(ext)s"
    if kind == "audio" and not job.get("codec"):
        # raw audio stream with the same extension as a video download (.webm)
        template = template.replace(".%(ext)s", " (audio).%(ext)s")

    opts = base_opts(s, logger)
    opts.update({
        "paths": {"home": outdir, "temp": workdir},
        "outtmpl": {"default": template},
        "windowsfilenames": True,
        "trim_file_name": 180,
        "continuedl": True,
        "overwrites": False,
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
    })
    if job.get("playlist"):
        opts["noplaylist"] = False
    pps = []
    embed_thumb = bool(job.get("embedThumbnail"))
    embed_meta = job.get("embedMetadata", True)
    sub_langs = job.get("subtitles") or []

    if kind == "video":
        opts["format"] = job["format"]
        container = job.get("container")
        if container in ("mp4", "webm", "mkv"):
            opts["merge_output_format"] = container
        if sub_langs:
            opts.update({"writesubtitles": True, "writeautomaticsub": True, "subtitleslangs": sub_langs})
            pps.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})
        if embed_thumb and container != "webm":
            opts["writethumbnail"] = True
            pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
            pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
    elif kind == "audio":
        codec = job.get("codec")
        opts["format"] = job.get("format") or ("ba[ext=m4a]/ba/b" if codec in ("m4a", "aac", "mp3") else "ba/b")
        if codec:
            pp = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
            if job.get("quality"):
                pp["preferredquality"] = str(job["quality"])
            pps.append(pp)
        if embed_thumb and codec in ("mp3", "m4a", "flac", "opus", "vorbis"):
            opts["writethumbnail"] = True
            pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg" if codec not in ("opus", "vorbis") else "png", "when": "before_dl"})
            pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
    elif kind == "raw":
        opts["format"] = job["format"]
        if "+" in job["format"]:
            opts["merge_output_format"] = job.get("container") or "mkv"
    elif kind == "hls":
        ht = job.get("height")
        ht = int(ht) if str(ht or "").isdigit() else None
        opts["format"] = (f"bv*[height<={ht}]+ba/b[height<={ht}]/bv*+ba/b" if ht else "bv*+ba/b")
        opts["merge_output_format"] = "mp4"
        opts["http_headers"] = clean_headers(job.get("headers"))
        opts["hls_prefer_native"] = True
        pps.append({"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"})
    elif kind == "thumbnail":
        opts.update({"skip_download": True, "writethumbnail": True})
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
    elif kind == "subs":
        opts.update({
            "skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
            "subtitleslangs": sub_langs or ["en.*", "en"],
        })
        pps.append({"key": "FFmpegSubtitlesConvertor", "format": job.get("subFormat") or "srt", "when": "before_dl"})
    else:
        raise ValueError(f"unknown kind {kind!r}")

    if job.get("headers") and kind != "hls":
        opts["http_headers"] = clean_headers(job["headers"])
    if embed_meta and kind in ("video", "audio"):
        pps.append({"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True})
    if not ffmpeg_path(s):
        pps = []    # every post-processor needs ffmpeg
    opts["postprocessors"] = pps

    if job.get("start") or job.get("end"):
        from yt_dlp.utils import download_range_func, parse_duration

        start = parse_duration(job.get("start") or "0") or 0
        end = parse_duration(job.get("end")) if job.get("end") else float("inf")
        opts["download_ranges"] = download_range_func(None, [(start, end)])
        tag = f" (clip {job.get('start') or '0'}-{job.get('end') or 'end'})".replace(":", ".")
        opts["outtmpl"] = {"default": template.replace(".%(ext)s", tag + ".%(ext)s")}
        opts["force_keyframes_at_cuts"] = True

    extra = job.get("extraOpts") or {}
    if extra.get("postprocessors"):
        opts["postprocessors"] = opts["postprocessors"] + extra.pop("postprocessors")
    opts.update(extra)
    return opts


def run_ytdlp(job, settings, emit, logger=None):
    import yt_dlp

    s = settings or {}
    outdir = _outdir(s)
    # Work in a private temp folder inside the save folder, so intermediate
    # files never collide with (or get deleted together with) existing files.
    workdir = tempfile.mkdtemp(prefix=".ytdl-tmp-", dir=outdir)
    CURRENT_WORKDIR[0] = workdir
    logger = logger or CollectingLogger()
    opts = build_opts(job, s, outdir, workdir, logger)
    state = {"last": 0.0, "final": None, "files": []}

    def hook(d):
        st = d.get("status")
        if st == "downloading":
            now = time.time()
            if now - state["last"] < 0.4:
                return
            state["last"] = now
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            emit({
                "type": "progress", "stage": "downloading",
                "file": os.path.basename(d.get("filename") or ""),
                "downloaded": done, "total": total,
                "percent": (done * 100.0 / total) if total else None,
                "speed": d.get("speed"), "eta": d.get("eta"),
                "fragment": d.get("fragment_index"), "fragments": d.get("fragment_count"),
            })
        elif st == "finished":
            emit({"type": "progress", "stage": "downloaded", "file": os.path.basename(d.get("filename") or ""), "percent": 100})

    def pp_hook(d):
        if d.get("status") == "started":
            emit({"type": "progress", "stage": "processing", "detail": d.get("postprocessor")})
        elif d.get("status") == "finished":
            fp = (d.get("info_dict") or {}).get("filepath")
            if fp:
                state["final"] = fp

    opts["progress_hooks"] = [hook]
    opts["postprocessor_hooks"] = [pp_hook]

    emit({"type": "progress", "stage": "starting", "percent": 0})
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(job.get("url") or "", download=True)
            info = ydl.sanitize_info(info) or {}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        CURRENT_WORKDIR[0] = None
    for e in (info.get("entries") or []):          # playlist
        for r in (e or {}).get("requested_downloads") or []:
            if r.get("filepath"):
                state["files"].append(r["filepath"])
    final = state["final"]
    reqs = info.get("requested_downloads") or []
    if reqs and reqs[-1].get("filepath"):
        final = reqs[-1]["filepath"]
    if not final and state["files"]:
        final = state["files"][-1]
    if not final and job.get("kind") in ("thumbnail", "subs"):
        final = outdir
    done = {"type": "done", "ok": True, "path": final, "dir": outdir, "title": info.get("title"),
            "warnings": logger.warnings[-5:]}
    if state["files"]:
        done["files"] = state["files"]
    emit(done)
    return done


# --------------------------------------------------------------------------
# Direct media: one .mp4/.ts URL, or many .ts segments joined
# --------------------------------------------------------------------------
class _Progress:
    def __init__(self, emit):
        self.emit = emit
        self.t0 = self.last = time.time()
        self.done = 0
        self.win = [(self.t0, 0)]

    def add(self, n, total=None, percent=None, force=False):
        self.done += n
        now = time.time()
        if not force and now - self.last < 0.4:
            return
        self.last = now
        self.win.append((now, self.done))
        self.win = [w for w in self.win if now - w[0] < 5] or [(now, self.done)]
        dt = now - self.win[0][0]
        speed = (self.done - self.win[0][1]) / dt if dt > 0 else None
        if percent is None and total:
            percent = min(100.0, self.done * 100.0 / total)
        eta = None
        if speed and total:
            eta = max(0, (total - self.done) / speed)
        elif percent:
            eta = (now - self.t0) * (100 - percent) / percent
        self.emit({"type": "progress", "stage": "downloading", "downloaded": self.done, "total": total,
                   "percent": percent, "speed": speed, "eta": eta})


def _opener(settings):
    import ssl
    import urllib.request

    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    handlers = [urllib.request.HTTPSHandler(context=ctx)]
    px = (settings or {}).get("proxy") or ""
    if px.startswith("http"):
        handlers.append(urllib.request.ProxyHandler({"http": px, "https": px}))
    return urllib.request.build_opener(*handlers)


def _fatal(e):
    return getattr(e, "code", 0) in (401, 403, 404, 410)


def run_direct(job, settings, emit, log=None):
    """Download .mp4 / .ts URLs with the page's headers; remux .ts -> .mp4 with ffmpeg."""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    s = settings or {}
    log = log or (lambda *a: None)
    kind = job.get("kind")
    outdir = _outdir(s)
    headers = clean_headers(job.get("headers"))
    opener = _opener(s)
    ff = ffmpeg_path(s)

    url = job.get("url") or ""
    if kind == "tsjoin":
        src_ext = "ts"
    else:
        src_ext = (job.get("srcExt") or os.path.splitext(url.split("#")[0].split("?")[0])[1].lstrip(".")).lower()
        if src_ext not in ("ts", "mp4", "m4v"):
            src_ext = "mp4"
    want = "ts" if job.get("container") == "ts" else ("m4v" if src_ext == "m4v" else "mp4")
    if want != "ts" and src_ext == "ts" and not ff:
        raise RuntimeError("ffmpeg is needed to convert .ts to .mp4 (install ffmpeg, or keep the .ts).")

    workdir = tempfile.mkdtemp(prefix=".ytdl-tmp-", dir=outdir)
    CURRENT_WORKDIR[0] = workdir
    raw = os.path.join(workdir, "download." + src_ext)
    prog = _Progress(emit)
    warnings = []
    emit({"type": "progress", "stage": "starting", "percent": 0})
    try:
        if kind == "tsjoin":
            urls = [u for u in (job.get("urls") or []) if isinstance(u, str) and u.startswith(("http://", "https://"))]
            if not urls:
                raise ValueError("no segment URLs")

            def get(iu):
                i, u = iu
                for attempt in range(6):
                    try:
                        with opener.open(urllib.request.Request(u, headers=headers), timeout=30) as r:
                            return r.read()
                    except Exception as e:
                        if attempt == 5 or _fatal(e):
                            raise RuntimeError(f"segment {i + 1}/{len(urls)} failed: {e}")
                        time.sleep(1 + attempt)

            with open(raw, "wb") as fh, ThreadPoolExecutor(max_workers=6) as pool:
                for i, data in enumerate(pool.map(get, enumerate(urls)), 1):
                    fh.write(data)
                    prog.add(len(data), percent=i * 100.0 / len(urls), force=(i == len(urls)))
        else:
            if not url.startswith(("http://", "https://")):
                raise ValueError("not an http(s) URL")
            got, total = 0, None
            with open(raw, "wb") as fh:
                for attempt in range(6):
                    h = dict(headers)
                    if got:
                        h["Range"] = f"bytes={got}-"
                    try:
                        with opener.open(urllib.request.Request(url, headers=h), timeout=30) as r:
                            if got and r.status != 206:      # server ignored Range: start over
                                fh.seek(0)
                                fh.truncate()
                                prog.done -= got
                                got = 0
                            cl = r.headers.get("Content-Length")
                            if cl and cl.isdigit():
                                total = got + int(cl)
                            while True:
                                chunk = r.read(1 << 17)
                                if not chunk:
                                    break
                                fh.write(chunk)
                                got += len(chunk)
                                prog.add(len(chunk), total=total)
                        if total is None or got >= total:
                            break
                    except Exception as e:
                        if attempt == 5 or _fatal(e):
                            raise
                        log("retrying after:", e)
                        time.sleep(1 + attempt)
            prog.add(0, total=total or got, force=True)

        if os.path.getsize(raw) == 0 or looks_like_html(raw):
            raise RuntimeError("The server sent a web page (or nothing) instead of video: the link expired or needs the page's login. "
                               "Reload the page, play the video again, and use the new link.")

        title = safe_name(job.get("title") or _name_from_url(url))
        if src_ext == "ts" and want != "ts":
            final = os.path.join(outdir, unique_base(outdir, title, want) + "." + want)
            emit({"type": "progress", "stage": "processing", "detail": "FFmpegRemux"})
            ok, err = remux_to_mp4(ff, raw, final)
            if not ok:
                log("remux failed:", err)
                final = os.path.join(outdir, unique_base(outdir, title, "ts") + ".ts")
                shutil.move(raw, final)
                warnings.append("Could not convert to MP4 (" + (err.splitlines()[-1] if err else "ffmpeg error") + "); saved the .ts instead.")
        else:
            final = os.path.join(outdir, unique_base(outdir, title, src_ext) + "." + src_ext)
            shutil.move(raw, final)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        CURRENT_WORKDIR[0] = None
    done = {"type": "done", "ok": True, "path": final, "dir": outdir, "title": job.get("title"), "warnings": warnings}
    emit(done)
    return done


def _name_from_url(url):
    from urllib.parse import unquote, urlsplit

    base = os.path.basename(unquote(urlsplit(url or "").path))
    return os.path.splitext(base)[0] or "video"
