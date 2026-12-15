#!/usr/bin/env bash
# Installs the native helper (ytdlx + yt-dlp) for the "YT Downloader" extension.
# macOS + Linux; Firefox/LibreWolf and Chrome/Chromium/Edge/Brave/Vivaldi. Run:  bash install.sh
set -euo pipefail

HOST_NAME="ytdl_helper"
EXT_ID="yt-dlp-panel-7f3a9c@local"
CHROME_ID="baahphlofedjpcgdiacgnimjjlfmnhgo"   # fixed by the "key" in manifest.chromium.json
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SRC_DIR")"   # repo / bundle root (has pyproject.toml)
OS="$(uname -s)"

if [[ "$OS" == "Darwin" ]]; then
  INSTALL_DIR="$HOME/Library/Application Support/ytdl-helper"
  MANIFEST_DIRS=(
    "$HOME/Library/Application Support/Mozilla/NativeMessagingHosts"
    "$HOME/Library/Application Support/LibreWolf/NativeMessagingHosts"
  )
  CHROME_BASES=(
    "$HOME/Library/Application Support/Google/Chrome"
    "$HOME/Library/Application Support/Chromium"
    "$HOME/Library/Application Support/Microsoft Edge"
    "$HOME/Library/Application Support/BraveSoftware/Brave-Browser"
    "$HOME/Library/Application Support/Vivaldi"
  )
else
  INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ytdl-helper"
  MANIFEST_DIRS=(
    "$HOME/.mozilla/native-messaging-hosts"
    "$HOME/.librewolf/native-messaging-hosts"
  )
  CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
  CHROME_BASES=(
    "$CFG/google-chrome" "$CFG/google-chrome-beta" "$CFG/chromium"
    "$CFG/microsoft-edge" "$CFG/BraveSoftware/Brave-Browser" "$CFG/vivaldi"
  )
fi

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }
ask()  { local a; read -r -p "$1 [y/N] " a </dev/tty || true; [[ "$a" =~ ^[Yy] ]]; }

# ---------------------------------------------------------------- python
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then
    PY="$(command -v "$c")"; break
  fi
done
if [[ -z "$PY" ]]; then
  warn "Python 3.10+ is required."
  if [[ "$OS" == "Darwin" ]]; then echo "   Install it with:  brew install python   (or from https://www.python.org/downloads/)"
  else echo "   Install it with your package manager, e.g.  sudo apt install python3 python3-venv"; fi
  exit 1
fi
say "Using Python: $PY ($("$PY" --version))"

# ---------------------------------------------------------------- files + venv
mkdir -p "$INSTALL_DIR"
cp "$SRC_DIR/ytdl_host.py" "$INSTALL_DIR/ytdl_host.py"

if [[ ! -x "$INSTALL_DIR/venv/bin/python" ]]; then
  say "Creating virtual environment in $INSTALL_DIR/venv"
  if ! "$PY" -m venv "$INSTALL_DIR/venv"; then
    warn "Could not create a venv. On Debian/Ubuntu run:  sudo apt install python3-venv   then re-run this script."
    exit 1
  fi
fi
say "Installing / updating ytdlx + yt-dlp"
"$INSTALL_DIR/venv/bin/python" -m pip install -q --disable-pip-version-check -U pip
"$INSTALL_DIR/venv/bin/python" -m pip install -q --disable-pip-version-check -U "$ROOT_DIR" "yt-dlp[default]"
mkdir -p "$HOME/.local/bin"
ln -sf "$INSTALL_DIR/venv/bin/ytdlx" "$HOME/.local/bin/ytdlx"
say "ytdlx command: $HOME/.local/bin/ytdlx"

cat > "$INSTALL_DIR/ytdl_host.sh" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/venv/bin/python" "$INSTALL_DIR/ytdl_host.py" "\$@"
EOF
chmod +x "$INSTALL_DIR/ytdl_host.sh" "$INSTALL_DIR/ytdl_host.py"

# ---------------------------------------------------------------- manifest
MANIFEST_JSON=$(cat <<EOF
{
  "name": "$HOST_NAME",
  "description": "yt-dlp helper for the YT Downloader extension",
  "path": "$INSTALL_DIR/ytdl_host.sh",
  "type": "stdio",
  "allowed_extensions": ["$EXT_ID"]
}
EOF
)
for d in "${MANIFEST_DIRS[@]}"; do
  # Always install for Firefox; only for LibreWolf if its profile dir exists
  if [[ "$d" == *ozilla* ]] || [[ -d "$(dirname "$d")" ]]; then
    mkdir -p "$d"
    printf '%s\n' "$MANIFEST_JSON" > "$d/$HOST_NAME.json"
    say "Registered native host: $d/$HOST_NAME.json"
  fi
done
CHROME_JSON=$(cat <<EOF
{
  "name": "$HOST_NAME",
  "description": "yt-dlp helper for the YT Downloader extension",
  "path": "$INSTALL_DIR/ytdl_host.sh",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://$CHROME_ID/"]
}
EOF
)
for b in "${CHROME_BASES[@]}"; do
  # Chromium-family browsers: only those that are installed (their profile folder exists)
  if [[ -d "$b" ]]; then
    mkdir -p "$b/NativeMessagingHosts"
    printf '%s\n' "$CHROME_JSON" > "$b/NativeMessagingHosts/$HOST_NAME.json"
    say "Registered native host: $b/NativeMessagingHosts/$HOST_NAME.json"
  fi
done
if [[ "$OS" != "Darwin" && -d "$HOME/.var/app/org.mozilla.firefox" ]]; then
  warn "Flatpak Firefox detected. Flatpak sandboxes block native helpers unless you grant access;"
  warn "the regular (distro/deb/tarball) or Snap Firefox is recommended for this extension."
fi

# ---------------------------------------------------------------- ffmpeg + deno
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.deno/bin"
install_pkg() {   # $1 = brew name, $2 = apt/dnf/pacman/zypper name
  if [[ "$OS" == "Darwin" ]]; then
    command -v brew >/dev/null || { warn "Homebrew not found: install from https://brew.sh then run: brew install $1"; return 1; }
    brew install "$1"
  elif command -v apt-get >/dev/null; then sudo apt-get update && sudo apt-get install -y "$2"
  elif command -v dnf >/dev/null; then sudo dnf install -y "$2"
  elif command -v pacman >/dev/null; then sudo pacman -S --needed --noconfirm "$2"
  elif command -v zypper >/dev/null; then sudo zypper install -y "$2"
  else warn "Unknown package manager: please install $2 manually."; return 1
  fi
}

if command -v ffmpeg >/dev/null; then
  say "ffmpeg found: $(command -v ffmpeg)"
else
  warn "ffmpeg not found. It is needed for anything above 360p, MP3 conversion, and embedding thumbnails."
  if ask "Install ffmpeg now?"; then install_pkg ffmpeg ffmpeg || true; fi
fi

if command -v deno >/dev/null || command -v node >/dev/null || command -v bun >/dev/null; then
  say "JavaScript runtime found: $(command -v deno || command -v node || command -v bun)"
else
  warn "No JavaScript runtime found. yt-dlp needs one (Deno recommended) to unlock all YouTube formats."
  if ask "Install Deno now?"; then
    if [[ "$OS" == "Darwin" ]] && command -v brew >/dev/null; then brew install deno
    else curl -fsSL https://deno.land/install.sh | sh -s -- -y; fi
  fi
fi

# ---------------------------------------------------------------- self-test
say "Self-test:"
"$INSTALL_DIR/venv/bin/python" - "$INSTALL_DIR/ytdl_host.py" <<'PYEOF'
import json, struct, subprocess, sys
p = subprocess.Popen([sys.executable, sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
d = json.dumps({"cmd": "ping"}).encode()
out, _ = p.communicate(struct.pack("<I", len(d)) + d, timeout=60)
r = json.loads(out[4:])
print("   ytdlx      :", r.get("ytdlx"))
print("   yt-dlp     :", r.get("ytdlp"))
print("   ffmpeg     :", r.get("ffmpeg") or "NOT FOUND")
print("   JS runtime :", ", ".join(r.get("jsRuntimes") or []) or "NOT FOUND")
print("   saves to   :", r.get("downloadDir"))
PYEOF
say "Done. Fully quit and restart your browser so it picks up the helper."
