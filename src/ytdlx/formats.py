"""Turn yt-dlp's format list into the ready-made presets shown in the extension panel."""
from .env import base_opts, ffmpeg_path


def size_of(f):
    return f.get("filesize") or f.get("filesize_approx")


def is_video_only(f):
    return f.get("vcodec") not in (None, "none") and f.get("acodec") in (None, "none")


def is_audio_only(f):
    return f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")


def is_muxed(f):
    return f.get("vcodec") not in (None, "none") and f.get("acodec") not in (None, "none")


def codec_name(c):
    c = (c or "").lower()
    for k, v in (("avc1", "H.264"), ("h264", "H.264"), ("av01", "AV1"), ("vp09", "VP9"),
                 ("vp9", "VP9"), ("hev1", "H.265"), ("hvc1", "H.265"), ("mp4a", "AAC"),
                 ("opus", "Opus"), ("vorbis", "Vorbis"), ("ac-3", "AC3"), ("ec-3", "E-AC3")):
        if c.startswith(k):
            return v
    return c.split(".")[0] if c else "?"


def _abr(f):
    return f.get("abr") or f.get("tbr") or 0


def _is_original_audio(f):
    # Skip dubbed/auto-translated or DRC tracks when picking a default
    note = (f.get("format_note") or "").lower()
    if "drc" in note or "dubbed" in note:
        return False
    lang_pref = f.get("language_preference")
    return lang_pref is None or lang_pref >= 0 or "original" in note


def best_audio(formats, exts):
    cands = [f for f in formats if is_audio_only(f) and f.get("ext") in exts and f.get("protocol", "").startswith("http")]
    orig = [f for f in cands if _is_original_audio(f)] or cands
    return max(orig, key=_abr) if orig else None




def list_formats(url, settings=None, logger=None):
    import yt_dlp

    s = settings or {}
    opts = base_opts(s, logger)
    opts["skip_download"] = True
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    info = ydl.sanitize_info(info)
    formats = [f for f in info.get("formats") or [] if f.get("ext") != "mhtml"]
    duration = info.get("duration") or 0

    def fsize(f):
        if not f:
            return 0
        n = size_of(f)
        if not n and f.get("tbr") and duration:
            n = int(f["tbr"] * 1000 / 8 * duration)
        return n or 0

    has_ff = bool(ffmpeg_path(s))

    a_m4a = best_audio(formats, ("m4a", "mp4"))
    a_webm = best_audio(formats, ("webm",))
    a_any = a_m4a or a_webm

    # ---- video presets: one MP4 + one WebM per (height, fps-class)
    groups = {}
    for f in formats:
        if not is_video_only(f) or not f.get("height"):
            continue
        h = f["height"]
        # Use the shorter side for vertical videos (shorts) so labels look right
        if f.get("width") and f["width"] < h:
            h = f["width"]
        fps = f.get("fps") or 30
        key = (h, 60 if fps > 30 else 30)
        groups.setdefault(key, []).append(f)

    def pick(cands, ext, prefer):
        c = [f for f in cands if f.get("ext") == ext]
        if not c:
            return None

        def score(f):
            vc = (f.get("vcodec") or "").lower()
            rank = 0
            for i, p in enumerate(prefer):
                if vc.startswith(p):
                    rank = len(prefer) - i
            return (rank, f.get("tbr") or 0)

        return max(c, key=score)

    video = []
    for (h, fpsc) in sorted(groups, key=lambda k: (k[0], k[1]), reverse=True):
        cands = groups[(h, fpsc)]
        label = f"{h}p{'60' if fpsc == 60 else ''}"
        tag = {4320: "8K", 2160: "4K", 1440: "2K", 1080: "Full HD", 720: "HD"}.get(h, "")
        for container, ext, prefer, aud in (
            ("mp4", "mp4", ("avc1", "av01", "hev1", "hvc1"), a_m4a or a_any),
            ("webm", "webm", ("vp09", "vp9", "av01"), a_webm or a_any),
        ):
            v = pick(cands, ext, prefer)
            if not v:
                continue
            sel = f"{v['format_id']}+{aud['format_id']}" if aud else v["format_id"]
            fallback = f"bv*[height<={h}][ext={ext}]+ba/bv*[height<={h}]+ba/b[height<={h}]/b"
            vs, as_ = fsize(v), fsize(aud)
            video.append({
                "label": label,
                "tag": tag,
                "height": h,
                "fps": v.get("fps"),
                "container": container,
                "vcodec": codec_name(v.get("vcodec")),
                "acodec": codec_name(aud.get("acodec")) if aud else None,
                "hdr": (v.get("dynamic_range") or "SDR") != "SDR",
                "size": (vs + (as_ or 0)) if vs else None,
                "format": f"{sel}/{fallback}",
                "needsFfmpeg": True,
            })

    # Single-file (muxed) formats work even without ffmpeg
    for f in formats:
        if is_muxed(f) and f.get("protocol", "").startswith("http"):
            h = f.get("height") or 0
            video.append({
                "label": f"{h}p" if h else (f.get("format_note") or "muxed"),
                "tag": "no merge",
                "height": h,
                "fps": f.get("fps"),
                "container": f.get("ext"),
                "vcodec": codec_name(f.get("vcodec")),
                "acodec": codec_name(f.get("acodec")),
                "hdr": False,
                "size": fsize(f) or None,
                "format": f["format_id"],
                "needsFfmpeg": False,
            })

    # ---- audio presets
    def est(kbps):
        return int(duration * kbps * 1000 / 8) if duration else None

    audio = []
    if a_any:
        src_kbps = int(_abr(a_any) or 0)
        audio += [
            {"id": "mp3-320", "label": "MP3", "detail": "320 kbps", "codec": "mp3", "quality": "320", "size": est(320), "needsFfmpeg": True},
            {"id": "mp3-192", "label": "MP3", "detail": "192 kbps", "codec": "mp3", "quality": "192", "size": est(192), "needsFfmpeg": True},
            {"id": "mp3-128", "label": "MP3", "detail": "128 kbps", "codec": "mp3", "quality": "128", "size": est(128), "needsFfmpeg": True},
        ]
        if a_m4a:
            audio.append({"id": "m4a", "label": "M4A", "detail": f"AAC original ~{int(_abr(a_m4a))} kbps, no re-encode",
                          "codec": "m4a", "format": a_m4a["format_id"] + "/ba[ext=m4a]/ba", "size": size_of(a_m4a), "needsFfmpeg": False})
        if a_webm:
            audio.append({"id": "opus", "label": "Opus", "detail": f"original ~{int(_abr(a_webm))} kbps, best quality",
                          "codec": "opus", "format": a_webm["format_id"] + "/ba[acodec^=opus]/ba", "size": size_of(a_webm), "needsFfmpeg": True})
            audio.append({"id": "webm-audio", "label": "WebM audio", "detail": "raw Opus stream, no conversion",
                          "codec": None, "format": a_webm["format_id"] + "/ba[ext=webm]/ba", "size": size_of(a_webm), "needsFfmpeg": False})
        audio += [
            {"id": "aac", "label": "AAC", "detail": "192 kbps (.aac)", "codec": "aac", "quality": "192", "size": est(192), "needsFfmpeg": True},
            {"id": "ogg", "label": "OGG Vorbis", "detail": "~192 kbps", "codec": "vorbis", "quality": "5", "size": est(192), "needsFfmpeg": True},
            {"id": "flac", "label": "FLAC", "detail": "lossless container (from ~" + str(src_kbps) + " kbps source)", "codec": "flac", "size": est(900), "needsFfmpeg": True},
            {"id": "wav", "label": "WAV", "detail": "uncompressed PCM", "codec": "wav", "size": est(1411), "needsFfmpeg": True},
        ]

    # ---- raw formats table
    raw = []
    for f in formats:
        kind = "video+audio" if is_muxed(f) else "video only" if is_video_only(f) else "audio only" if is_audio_only(f) else "other"
        raw.append({
            "id": f.get("format_id"),
            "ext": f.get("ext"),
            "kind": kind,
            "res": f.get("resolution") or (f"{f.get('width')}x{f.get('height')}" if f.get("height") else "audio"),
            "fps": f.get("fps"),
            "vcodec": codec_name(f.get("vcodec")) if f.get("vcodec") not in (None, "none") else None,
            "acodec": codec_name(f.get("acodec")) if f.get("acodec") not in (None, "none") else None,
            "tbr": f.get("tbr"),
            "size": size_of(f),
            "note": f.get("format_note") or "",
            "lang": f.get("language"),
            "protocol": f.get("protocol"),
        })

    subs = sorted((info.get("subtitles") or {}).keys())
    auto = info.get("automatic_captions") or {}
    auto_langs = [l for l in auto.keys() if l.endswith("-orig")]
    auto_langs += [l for l in ("en", "es", "fr", "de", "pt", "ja", "ko", "zh-Hans", "ru", "ar", "hi", "it", "nl", "tr") if l in auto]

    return {
        "ok": True,
        "id": info.get("id"),
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
        "duration": duration,
        "thumbnail": info.get("thumbnail"),
        "isLive": bool(info.get("is_live")),
        "ffmpeg": has_ff,
        "video": video,
        "audio": audio,
        "raw": raw,
        "subtitles": subs,
        "autoSubtitles": auto_langs,
        "warnings": opts["logger"].warnings[-5:],
    }

