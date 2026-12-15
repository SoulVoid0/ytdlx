"""Named download presets for the CLI. Each one is a partial job (see jobs.py)."""


def _video(h, ext):
    hf = f"[height<={h}]" if h else ""
    if ext == "mp4":
        fmt = f"bv*{hf}[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/bv*{hf}[ext=mp4]+ba[ext=m4a]/bv*{hf}+ba/b{hf}/b"
    elif ext == "webm":
        fmt = f"bv*{hf}[ext=webm]+ba[ext=webm]/bv*{hf}+ba/b{hf}/b"
    else:
        fmt = f"bv*{hf}+ba/b{hf}/b"
    return {"kind": "video", "format": fmt, "container": ext}


PRESETS = {
    # video
    "mp4": (_video(None, "mp4"), "Best H.264/AAC MP4 (plays everywhere)"),
    **{f"mp4-{h}": (_video(h, "mp4"), f"MP4 up to {h}p") for h in (2160, 1440, 1080, 720, 480, 360)},
    "webm": (_video(None, "webm"), "Best VP9/Opus WebM"),
    **{f"webm-{h}": (_video(h, "webm"), f"WebM up to {h}p") for h in (2160, 1440, 1080, 720)},
    "best": (_video(None, "mkv"), "Best quality of any codec (AV1/VP9), MKV"),
    # audio
    "mp3": ({"kind": "audio", "codec": "mp3", "quality": "320"}, "MP3 320 kbps"),
    "mp3-192": ({"kind": "audio", "codec": "mp3", "quality": "192"}, "MP3 192 kbps"),
    "mp3-128": ({"kind": "audio", "codec": "mp3", "quality": "128"}, "MP3 128 kbps"),
    "m4a": ({"kind": "audio", "codec": "m4a", "format": "ba[ext=m4a]/ba"}, "Original AAC audio, no re-encode"),
    "opus": ({"kind": "audio", "codec": "opus", "format": "ba[acodec^=opus]/ba"}, "Original Opus audio"),
    "aac": ({"kind": "audio", "codec": "aac", "quality": "192"}, "AAC 192 kbps (.aac)"),
    "ogg": ({"kind": "audio", "codec": "vorbis", "quality": "5"}, "OGG Vorbis ~192 kbps"),
    "flac": ({"kind": "audio", "codec": "flac"}, "FLAC"),
    "wav": ({"kind": "audio", "codec": "wav"}, "WAV (uncompressed)"),
    "audio": ({"kind": "audio", "codec": None, "format": "ba/b"}, "Best audio stream as-is"),
    # other
    "thumb": ({"kind": "thumbnail"}, "Thumbnail as JPG"),
    "subs": ({"kind": "subs"}, "Subtitles only (use --subs and --sub-format)"),
}


def get(name):
    try:
        return dict(PRESETS[name][0])
    except KeyError:
        raise SystemExit(f"unknown preset {name!r}; see: ytdlx --list-presets") from None
