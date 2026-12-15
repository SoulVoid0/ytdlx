"""ytdlx command line.

    ytdlx URL                              best MP4 (H.264/AAC) into your Downloads folder
    ytdlx -p mp3 URL                       MP3 320 kbps with cover art
    ytdlx -p mp4-1080 --clip 1:00-2:30 URL clip a section
    ytdlx --referer https://site/ https://cdn.site/master.m3u8
    ytdlx --join seg-1.ts seg-2.ts ...     join .ts segments into one MP4
    ytdlx URL -- --write-description       anything after -- goes straight to yt-dlp
"""
import argparse
import json
import os
import subprocess
import sys

from . import __version__, jobs, presets
from .env import CollectingLogger, augment_path, default_download_dir, ffmpeg_path, js_runtimes
from .util import friendly_error


# --------------------------------------------------------------------------
# config file
# --------------------------------------------------------------------------
def config_path():
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ytdlx", "config.json")


CONFIG_EXAMPLE = {
    "preset": "mp4",
    "downloadDir": "",
    "filenameTemplate": "%(title)s [%(id)s].%(ext)s",
    "embedThumbnail": True,
    "embedMetadata": True,
    "useCookies": False,
    "cookieBrowser": "firefox",
    "proxy": "",
    "ffmpegPath": "",
}


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"ytdlx: ignoring bad config {config_path()}: {e}", file=sys.stderr)
        return {}


# --------------------------------------------------------------------------
# args
# --------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(
        prog="ytdlx",
        description="yt-dlp with presets, header-aware HLS/.ts/.mp4 grabbing and .ts joining.",
        epilog="Arguments after `--` are passed to yt-dlp unchanged. Config file: " + config_path(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("urls", nargs="*", metavar="URL")
    p.add_argument("-p", "--preset", help="download preset (default: mp4, or 'preset' in the config). See --list-presets")
    p.add_argument("-f", "--format", help="raw yt-dlp format selector (overrides the preset's)")
    p.add_argument("-o", "--output-dir", help="save folder (default: your Downloads folder)")
    p.add_argument("--choose-dir", action="store_true", help="pick the save folder in a dialog (add --save-dir to remember it)")
    p.add_argument("--save-dir", action="store_true", help="store the chosen/-o folder as the default in the config file")
    p.add_argument("-t", "--template", help="file name template, e.g. '%%(uploader)s/%%(title)s.%%(ext)s'")
    p.add_argument("--clip", metavar="START-END", help="download only a section, e.g. 1:30-2:45, 90-, -0:30")
    p.add_argument("--subs", metavar="LANGS", help="subtitle languages, comma separated (embedded in video; files with -p subs)")
    p.add_argument("--sub-format", default="srt", choices=["srt", "vtt", "ass", "lrc"])
    p.add_argument("--thumb", dest="embed_thumb", action="store_true", default=None, help="embed cover art")
    p.add_argument("--no-thumb", dest="embed_thumb", action="store_false")
    p.add_argument("--no-meta", dest="embed_meta", action="store_false", default=None, help="don't write metadata/chapters")
    p.add_argument("--playlist", action="store_true", help="download the whole playlist if the URL has one")
    p.add_argument("--cookies", metavar="BROWSER", help="use cookies from firefox / chrome / edge / brave / ...")
    p.add_argument("--proxy")
    p.add_argument("--ffmpeg", metavar="PATH", help="ffmpeg executable (if not on PATH)")
    g = p.add_argument_group("any-site media (.m3u8 / .ts / .mp4)")
    g.add_argument("-H", "--header", action="append", default=[], metavar="'Name: value'",
                   help="request header (Referer, Origin, Cookie, User-Agent, Authorization); repeatable")
    g.add_argument("--referer")
    g.add_argument("--user-agent")
    g.add_argument("--title", help="file name for direct/HLS downloads (default: from the URL)")
    g.add_argument("--height", type=int, help="HLS: highest quality to pick, e.g. 720")
    g.add_argument("--join", action="store_true", help="treat all URLs as .ts segments and join them in order")
    g.add_argument("--keep-ts", action="store_true", help="save .ts as .ts instead of remuxing to MP4")
    i = p.add_argument_group("info")
    i.add_argument("--list-presets", action="store_true")
    i.add_argument("--formats", action="store_true", help="show the ready-made presets the browser panel offers for URL")
    i.add_argument("--check", action="store_true", help="show yt-dlp / ffmpeg / JS runtime status")
    i.add_argument("--update", action="store_true", help="update yt-dlp (pip install -U yt-dlp[default])")
    i.add_argument("--init-config", action="store_true", help="write an example config file")
    i.add_argument("-v", "--verbose", action="store_true")
    i.add_argument("-q", "--quiet", action="store_true")
    i.add_argument("--json", action="store_true", help="print results / progress as JSON lines")
    i.add_argument("-V", "--version", action="version", version=f"ytdlx {__version__}")
    return p


def ytdlp_passthrough(extra):
    """Turn raw yt-dlp CLI args into the option keys they change."""
    if not extra:
        return {}
    from yt_dlp import parse_options

    base = parse_options([]).ydl_opts
    given = parse_options(extra).ydl_opts
    return {k: v for k, v in given.items() if base.get(k) != v}


def url_kind(url):
    path = url.split("#")[0].split("?")[0].lower()
    if path.endswith(".m3u8"):
        return "hls"
    if path.endswith(".ts"):
        return "ts"
    if path.endswith((".mp4", ".m4v")):
        return "mp4"
    return None


def make_job(url, a, cfg, extra_opts, headers):
    k = None if a.preset else url_kind(url)   # an explicit preset wins over auto-detection
    start, end = None, None
    if a.clip:
        start, _, end = a.clip.partition("-")
        start, end = start.strip() or None, end.strip() or None
    if k == "hls" or (k == "mp4" and (start or end)):
        job = {"kind": "hls", "height": a.height}
    elif k in ("ts", "mp4"):
        job = {"kind": "file", "container": "ts" if a.keep_ts else None, "srcExt": None}
    else:
        job = presets.get(a.preset or cfg.get("preset") or "mp4")
    job.update({"url": url, "headers": headers, "title": a.title, "start": start, "end": end,
                "playlist": a.playlist, "extraOpts": dict(extra_opts)})
    if a.format and job["kind"] in ("video", "audio", "hls"):
        job["format"] = a.format
        if job["kind"] == "hls":
            job["extraOpts"]["format"] = a.format
    if a.subs:
        job["subtitles"] = [s.strip() for s in a.subs.split(",") if s.strip()]
    job["subFormat"] = a.sub_format
    job["embedThumbnail"] = cfg.get("embedThumbnail", True) if a.embed_thumb is None else a.embed_thumb
    job["embedMetadata"] = cfg.get("embedMetadata", True) if a.embed_meta is None else a.embed_meta
    if job["kind"] == "file" and (start or end):
        print("ytdlx: --clip is not supported for .ts files; downloading the whole file", file=sys.stderr)
    return job


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------
def _fmt_bytes(n):
    if not n:
        return "?"
    for u in ("B", "KiB", "MiB", "GiB"):
        if n < 1024:
            return f"{n:.1f}{u}" if u != "B" else f"{n}B"
        n /= 1024
    return f"{n:.1f}TiB"


def _fmt_eta(s):
    if s is None:
        return "--:--"
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


class Printer:
    def __init__(self, quiet=False, as_json=False):
        self.quiet, self.as_json = quiet, as_json
        self.tty = sys.stderr.isatty()

    def __call__(self, m):
        if self.as_json:
            print(json.dumps(m, ensure_ascii=False), flush=True)
            return
        if self.quiet:
            return
        t, st = m.get("type"), m.get("stage")
        if t == "progress" and st == "downloading":
            pct = m.get("percent")
            frag = f" frag {m['fragment']}/{m['fragments']}" if m.get("fragments") else ""
            line = (f"  {pct:5.1f}%" if pct is not None else "    ?  ") + \
                   f"  {_fmt_bytes(m.get('downloaded'))}/{_fmt_bytes(m.get('total'))}" + \
                   f"  {_fmt_bytes(m.get('speed'))}/s  ETA {_fmt_eta(m.get('eta'))}{frag}"
            if self.tty:
                sys.stderr.write("\r" + line.ljust(70))
                sys.stderr.flush()
        elif t == "progress" and st == "processing":
            self._nl()
            print(f"  processing: {m.get('detail')}", file=sys.stderr)
        elif t == "done":
            self._nl()
            for w in m.get("warnings") or []:
                print("  warning:", w, file=sys.stderr)
            for f in m.get("files") or [m.get("path")]:
                print(f)

    def _nl(self):
        if self.tty:
            sys.stderr.write("\r" + " " * 70 + "\r")


# --------------------------------------------------------------------------
# info commands
# --------------------------------------------------------------------------
def cmd_check(settings):
    import yt_dlp

    ff = ffmpeg_path(settings)
    print(f"ytdlx      {__version__}")
    print(f"yt-dlp     {yt_dlp.version.__version__}")
    print(f"python     {sys.version.split()[0]} ({sys.executable})")
    print(f"ffmpeg     {ff or 'NOT FOUND (needed for merging, MP3, .ts -> MP4)'}")
    print(f"JS runtime {', '.join(js_runtimes()) or 'NOT FOUND (install Deno for all YouTube formats)'}")
    print(f"saves to   {os.path.expanduser(settings.get('downloadDir') or default_download_dir())}")
    print(f"config     {config_path()}{'' if os.path.exists(config_path()) else ' (none)'}")


def cmd_update():
    return subprocess.call([sys.executable, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default]"])


def cmd_formats(url, settings, as_json):
    from .formats import list_formats

    r = list_formats(url, settings, CollectingLogger(show_errors=False))
    if as_json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return
    print(f"{r['title']}  ({r.get('uploader') or ''}, {_fmt_eta(r.get('duration'))})")
    print("\nVIDEO")
    for v in r["video"]:
        hdr = " HDR" if v["hdr"] else ""
        print(f"  {v['label']:<8}{v['container']:<5} {v['vcodec']:<6}{(v['acodec'] or '-'):<6}{hdr:<4} {_fmt_bytes(v['size']):>9}   -f '{v['format'].split('/')[0]}'")
    print("\nAUDIO")
    for x in r["audio"]:
        print(f"  {x['label']:<11}{x['detail']:<48} {_fmt_bytes(x.get('size')):>9}   -p {x['id']}")
    if r["subtitles"] or r["autoSubtitles"]:
        print("\nSUBTITLES  ", ", ".join(r["subtitles"]) or "-", "  auto:", ", ".join(r["autoSubtitles"]) or "-")


# --------------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        k = argv.index("--")
        argv, extra = argv[:k], argv[k + 1:]
    a = build_parser().parse_args(argv)
    augment_path()

    if a.list_presets:
        for name, (_, desc) in presets.PRESETS.items():
            print(f"  {name:<11} {desc}")
        return 0
    if a.init_config:
        path = config_path()
        if os.path.exists(path):
            print(f"exists: {path}")
            return 1
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(CONFIG_EXAMPLE, f, indent=2)
        print(path)
        return 0
    if a.update:
        return cmd_update()

    cfg = load_config()
    settings = {k: cfg[k] for k in ("downloadDir", "filenameTemplate", "useCookies", "cookieBrowser", "proxy", "ffmpegPath") if cfg.get(k)}
    if a.choose_dir:
        from .picker import choose_folder

        picked = choose_folder(a.output_dir or settings.get("downloadDir") or default_download_dir())
        if not picked:
            print("ytdlx: no folder chosen", file=sys.stderr)
            return 1
        a.output_dir = picked
        print(f"saving to {picked}", file=sys.stderr)
    if a.output_dir:
        settings["downloadDir"] = os.path.abspath(os.path.expanduser(a.output_dir))
        if a.save_dir:
            cfg["downloadDir"] = settings["downloadDir"]
            os.makedirs(os.path.dirname(config_path()), exist_ok=True)
            with open(config_path(), "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            print(f"default save folder: {settings['downloadDir']} ({config_path()})", file=sys.stderr)
            if not a.urls:
                return 0
    if a.template:
        settings["filenameTemplate"] = a.template
    if a.cookies:
        settings.update(useCookies=True, cookieBrowser=a.cookies)
    if a.proxy:
        settings["proxy"] = a.proxy
    if a.ffmpeg:
        settings["ffmpegPath"] = a.ffmpeg

    if a.check:
        cmd_check(settings)
        return 0
    if not a.urls:
        build_parser().print_usage(sys.stderr)
        return 2
    if a.formats:
        rc = 0
        for u in a.urls:
            try:
                cmd_formats(u, settings, a.json)
            except Exception as e:
                rc = 1
                msg, hints = friendly_error(e)
                print(f"ytdlx: {u}: {msg}", file=sys.stderr)
                for h in hints:
                    print("  hint:", h, file=sys.stderr)
        return rc

    headers = {}
    for h in a.header:
        name, sep, value = h.partition(":")
        if not sep:
            print(f"ytdlx: bad header {h!r} (use 'Name: value')", file=sys.stderr)
            return 2
        headers[name.strip()] = value.strip()
    if a.referer:
        headers["Referer"] = a.referer
    if a.user_agent:
        headers["User-Agent"] = a.user_agent

    try:
        extra_opts = ytdlp_passthrough(extra)
    except SystemExit:
        print("ytdlx: yt-dlp rejected the arguments after --", file=sys.stderr)
        return 2

    out = Printer(a.quiet, a.json)
    logger = CollectingLogger(verbose=a.verbose, echo=(lambda s: None) if a.quiet else None, show_errors=a.verbose)
    if a.join:
        todo = [{"kind": "tsjoin", "urls": a.urls, "url": a.urls[0], "headers": headers,
                 "title": a.title or "joined", "container": "ts" if a.keep_ts else None}]
    else:
        todo = [make_job(u, a, cfg, extra_opts, headers) for u in a.urls]

    failed = 0
    for job in todo:
        try:
            jobs.run(job, settings, out, logger)
        except KeyboardInterrupt:
            print("\ncancelled", file=sys.stderr)
            return 130
        except Exception as e:
            failed += 1
            msg, hints = friendly_error(e, job.get("kind"))
            if a.json:
                print(json.dumps({"type": "error", "url": job.get("url"), "error": msg, "hints": hints}), flush=True)
            else:
                print(f"ytdlx: {job.get('url')}: {msg}", file=sys.stderr)
                for h in hints:
                    print("  hint:", h, file=sys.stderr)
    return 1 if failed else 0
