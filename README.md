# ytdlx + YT Downloader extension

Two things in one repo:

1. **`ytdlx`**: a custom downloader built on top of [yt-dlp](https://github.com/yt-dlp/yt-dlp). It adds ready-made presets, header-aware grabbing of `.m3u8` / `.ts` / `.mp4` from any site, `.ts` segment joining, clip ranges and sensible defaults (MP4 output, cover art, metadata, Downloads folder). Use it from a terminal, or as a Python library.
2. **YT Downloader**: a browser extension for **Firefox** and **Chromium browsers** (Chrome, Edge, Brave, Opera, Vivaldi). It puts a Download button on YouTube and lists the HLS/TS/MP4 media playing on any page. It drives `ytdlx` through a small native helper, so the extension and the CLI share one engine.

`ytdlx` imports yt-dlp instead of forking it. You get every yt-dlp fix with `ytdlx --update` (or **Update yt-dlp** in the extension), and nothing has to be merged by hand.

```
src/ytdlx/        the ytdlx package (CLI + engine)
  cli.py            command line
  jobs.py           download engine (yt-dlp jobs + direct .mp4/.ts/segment joining)
  formats.py        turns yt-dlp's format list into the panel's presets
  presets.py        CLI presets (mp4-1080, mp3, flac, ...)
  env.py, util.py   ffmpeg / JS runtime detection, base options, helpers
extension/        browser extension source (manifest.json = Firefox, manifest.chromium.json = Chromium)
native-host/      ytdl_host.py (native messaging bridge) + installers
tools/build.py    builds dist/ (Firefox .xpi + Chromium .zip)
```

Prebuilt packages are on the [Releases](../../releases) page. Publishing a release (or pushing a `v*` tag) runs `.github/workflows/release.yml`, which builds the Firefox `.xpi` and the Chromium `.zip` and attaches them.

---

## 1. Install the helper (and the `ytdlx` command)

You need **Python 3.10+**. The installer offers to install **ffmpeg** and **Deno** if they're missing. ffmpeg is needed for merging, MP3 conversion and `.ts`→MP4. Deno lets yt-dlp unlock every YouTube format.

Download this repo (green **Code** button → *Download ZIP*, or the release's *Source code*), unzip it, then:

| OS | Run |
|---|---|
| **Windows** | double-click `native-host\install.bat` (answer `y` to the winget offers) |
| **macOS** | `brew install python ffmpeg deno`, then `bash native-host/install.sh` |
| **Linux** | `sudo apt install python3 python3-venv ffmpeg`, then `bash native-host/install.sh` |

The installer:
- creates a private venv (Windows: `%LOCALAPPDATA%\ytdl-helper`; macOS: `~/Library/Application Support/ytdl-helper`; Linux: `~/.local/share/ytdl-helper`) and installs `ytdlx` + `yt-dlp[default]` into it
- registers the helper for Firefox, LibreWolf, Chrome, Chromium, Edge, Brave, Vivaldi and Opera
- puts `ytdlx` on your PATH (Windows: a shim in `ytdl-helper\bin`; open a new terminal afterwards. macOS/Linux: `~/.local/bin/ytdlx`)
- runs a self-test that prints the ytdlx / yt-dlp / ffmpeg / JS runtime versions

**Fully quit and reopen the browser** afterwards. Re-run the installer after updating this repo. To remove everything, run `native-host/uninstall.bat` or `uninstall.sh`.

Only want the CLI? Run `pip install .` in the repo folder (or `pipx install .`).

## 2. Install the extension

### Chrome, Edge, Brave, Opera, Vivaldi
1. Download `yt-downloader-chromium-<version>.zip` from Releases and unzip it to a folder you'll keep. Or run `python tools/build.py` and use `dist/chromium`.
2. Open the extensions page (`chrome://extensions`, `edge://extensions`, `brave://extensions`, `opera://extensions`, `vivaldi://extensions`).
3. Turn on **Developer mode** → **Load unpacked** → pick the unzipped folder.

The extension ID is always `baahphlofedjpcgdiacgnimjjlfmnhgo` (fixed by the `key` in the manifest), which is what the helper allows. It stays installed across restarts. Don't delete the folder.

### Firefox (and LibreWolf, Zen, Waterfox, Floorp)
Release Firefox only keeps **signed** add-ons installed.
- **Quick test:** `about:debugging#/runtime/this-firefox` → *Load Temporary Add-on* → pick the `.xpi` (it's removed when Firefox closes).
- **Permanent, private signing (free):** create API keys at <https://addons.mozilla.org/developers/addon/api/key/>, then
  `npx web-ext sign --channel=unlisted -s dist/firefox --api-key=JWT_ISSUER --api-secret=JWT_SECRET`
  and install the signed `.xpi` it returns. The add-on stays private (unlisted). You can also let GitHub do it: add the repo secrets `AMO_JWT_ISSUER` and `AMO_JWT_SECRET`, and every `v*` tag gets a signed `.xpi` on its release (see `.github/workflows/release.yml`).
- **No signing:** Firefox Developer Edition, Nightly or ESR with `xpinstall.signatures.required` = `false` in `about:config`.

Safari isn't supported (it needs an Xcode-built app wrapper).

## 3. Use the extension
- **YouTube:** a red **Download** button next to Like/Share (round button on Shorts). Tabs: **Video** (every resolution, MP4 or WebM, HDR/60 fps), **Audio** (MP3 320/192/128, M4A, Opus, AAC, OGG, FLAC, WAV), **All formats**, **Subs & more** (subtitles, thumbnail, clip a section).
- **Any site:** the toolbar icon shows a blue count when a page loads `.m3u8`, `.ts` or `.mp4` media. Click it to pick a quality and download as MP4, convert or join `.ts`, or paste any link (including pages yt-dlp supports). The page's Referer, Origin, Cookie, User-Agent and Authorization headers are passed to the helper, so session-protected links still work. DRM streams (Widevine / SAMPLE-AES) can't be downloaded.
- **Where files go:** click **Change…** (toolbar popup, the YouTube panel's *Subs & more* tab, or **Browse…** in Settings) to pick the save folder in your system's folder dialog. Tick **Ask where to save every time** to get the dialog for each download.
- **Settings:** save folder, file name template, cover art and metadata, browser cookies, ffmpeg path, proxy.

---

## ytdlx CLI

```bash
ytdlx URL                                  # best H.264/AAC MP4 → Downloads
ytdlx -p mp3 URL                           # MP3 320 kbps with cover art + tags
ytdlx -p mp4-1080 --clip 1:30-2:45 URL     # 1080p clip
ytdlx -p best --subs en,de URL             # best quality (AV1/VP9) MKV, subtitles embedded
ytdlx -p flac --playlist PLAYLIST_URL      # whole playlist
ytdlx --formats URL                        # the presets the browser panel would show
ytdlx --cookies firefox URL                # age-restricted / "confirm you're not a bot"

# any-site media (the extension's toolbar list, on the command line)
ytdlx --referer https://site.example/ https://cdn.example/master.m3u8      # HLS → MP4
ytdlx --height 720 -H "Cookie: a=b" https://cdn.example/master.m3u8
ytdlx https://cdn.example/video.ts                     # .ts → MP4 (lossless remux); --keep-ts to keep it
ytdlx --join --title "My video" https://cdn.example/seg-{1..120}.ts   # join segments in order

# anything after -- goes to yt-dlp unchanged
ytdlx -p mp4-720 URL -- --write-description --sponsorblock-remove sponsor
```

| Option | |
|---|---|
| `-p, --preset` | `mp4` (default), `mp4-2160/1440/1080/720/480/360`, `webm`, `webm-2160/1440/1080/720`, `best`, `mp3`, `mp3-192`, `mp3-128`, `m4a`, `opus`, `aac`, `ogg`, `flac`, `wav`, `audio`, `thumb`, `subs` (`--list-presets`) |
| `-f, --format` | raw yt-dlp format selector |
| `-o, --output-dir` / `-t, --template` | save folder / yt-dlp file name template |
| `--choose-dir`, `--save-dir` | pick the save folder in a dialog; `--save-dir` remembers it (or `-o`) as the default |
| `--clip START-END` | `1:30-2:45`, `90-`, `-0:30` |
| `--subs LANGS`, `--sub-format` | subtitles (embedded in video; files with `-p subs`) |
| `--thumb / --no-thumb`, `--no-meta` | cover art, metadata/chapters |
| `-H`, `--referer`, `--user-agent` | request headers for protected media |
| `--title`, `--height`, `--join`, `--keep-ts` | any-site media |
| `--cookies BROWSER`, `--proxy`, `--ffmpeg PATH` | |
| `--check`, `--update`, `--init-config` | status, update yt-dlp, write a config file |
| `--json` | progress and results as JSON lines (for scripts) |

URLs ending in `.m3u8`, `.ts` or `.mp4` are detected automatically. If you pass `-p`, that preset is used instead.

**Config file** (`ytdlx --init-config` writes one): `%APPDATA%\ytdlx\config.json` or `~/.config/ytdlx/config.json`. Keys: `preset`, `downloadDir`, `filenameTemplate`, `embedThumbnail`, `embedMetadata`, `useCookies`, `cookieBrowser`, `proxy`, `ffmpegPath`.

**As a library:**
```python
from ytdlx import jobs, presets
job = presets.get("mp3") | {"url": "https://www.youtube.com/watch?v=..."}
jobs.run(job, {"downloadDir": "D:/Music"}, emit=print)
```

---

## Troubleshooting
| Problem | Fix |
|---|---|
| "The yt-dlp helper is not installed" | Run the installer again, then fully quit and reopen the browser. In Chromium browsers, check that the extension ID is `baahphlofedjpcgdiacgnimjjlfmnhgo`. |
| HTTP 403, "unable to extract", "n challenge" | YouTube changed something: click **Update yt-dlp** (or run `ytdlx --update`). |
| Only 360p / "Requested format not available" | Install Deno, then restart the browser. |
| "Sign in to confirm you're not a bot" / age-restricted | Turn on **Use browser cookies** (CLI: `--cookies firefox`). On Windows, yt-dlp often can't read Chrome/Edge cookies because of Chromium's app-bound encryption. Firefox cookies work reliably. |
| A site's video isn't listed | Play it, then reopen the menu. DASH (`.mpd`) and blob-only streams aren't detected. Paste the page URL into the paste box instead. |
| Logs | Firefox: Browser Console (`Ctrl+Shift+J`). Chromium: extensions page → *service worker* → Inspect. |

## Build
```bash
python tools/build.py      # → dist/firefox, dist/chromium, .xpi and .zip
```

*For personal use. Respect sites' terms and creators' copyrights. Only download content you have the right to.*
