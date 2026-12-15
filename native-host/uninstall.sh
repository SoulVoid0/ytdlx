#!/usr/bin/env bash
# Removes the native helper (macOS + Linux).
set -eu
NAME="ytdl_helper.json"
if [[ "$(uname -s)" == "Darwin" ]]; then
  S="$HOME/Library/Application Support"
  rm -rf "${S:?}/ytdl-helper"
  for b in Mozilla LibreWolf Google/Chrome Chromium "Microsoft Edge" BraveSoftware/Brave-Browser Vivaldi; do
    rm -f "${S:?}/${b:?}/NativeMessagingHosts/$NAME"
  done
else
  C="${XDG_CONFIG_HOME:-$HOME/.config}"
  D="${XDG_DATA_HOME:-$HOME/.local/share}"
  rm -rf "${D:?}/ytdl-helper"
  rm -f "$HOME/.mozilla/native-messaging-hosts/$NAME" "$HOME/.librewolf/native-messaging-hosts/$NAME"
  for b in google-chrome google-chrome-beta chromium microsoft-edge BraveSoftware/Brave-Browser vivaldi; do
    rm -f "${C:?}/${b:?}/NativeMessagingHosts/$NAME"
  done
fi
if [[ -L "$HOME/.local/bin/ytdlx" ]]; then rm -f "$HOME/.local/bin/ytdlx"; fi
echo "Native helper removed."
