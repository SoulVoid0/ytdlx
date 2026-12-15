"""Native "choose a folder" dialog, used by the extension (Browse… / Ask every time) and `ytdlx --choose-dir`.

Returns the chosen absolute path, or None if the user cancelled.
Windows: Tk's modern folder dialog (falls back to PowerShell). macOS: AppleScript. Linux: zenity / kdialog / Tk.
"""
import os
import shutil
import subprocess
import sys

from .env import no_window

TITLE = "Choose where to save downloads"


def _initial(initial):
    d = os.path.expanduser(initial or "")
    while d and not os.path.isdir(d):
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent
    return d


def _tk(initial):
    import tkinter
    from tkinter import filedialog

    root = tkinter.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)   # otherwise the dialog can open behind the browser
        root.update()
        root.lift()
        root.focus_force()
        p = filedialog.askdirectory(parent=root, title=TITLE, initialdir=initial or None, mustexist=False)
    finally:
        root.destroy()
    return os.path.normpath(p) if p else None


def _powershell(initial):
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false};"
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
        f"$d.Description = '{TITLE}'; $d.ShowNewFolderButton = $true;"
        "if ($env:YTDLX_INITIAL) { $d.SelectedPath = $env:YTDLX_INITIAL };"
        "if ($d.ShowDialog($o) -eq 'OK') { [Console]::Out.Write($d.SelectedPath) }"
    )
    env = dict(os.environ, YTDLX_INITIAL=initial or "")
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True,
                       env=env, **no_window())
    return r.stdout.strip() or None


def _osascript(initial):
    script = f'POSIX path of (choose folder with prompt "{TITLE}"'
    if initial:
        script += f' default location (POSIX file "{initial}")'
    script += ")"
    # Ask System Events so the dialog comes to the front even when launched from a background helper
    r = subprocess.run(["osascript", "-e", 'tell application "System Events" to activate', "-e",
                        f'tell application "System Events" to {script}'], capture_output=True, text=True)
    p = r.stdout.strip()
    return p.rstrip("/") or "/" if p else None


def _linux(initial):
    start = (initial or os.path.expanduser("~")).rstrip("/") + "/"
    if shutil.which("zenity"):
        r = subprocess.run(["zenity", "--file-selection", "--directory", "--title", TITLE, "--filename", start],
                           capture_output=True, text=True)
        return r.stdout.strip() or None
    if shutil.which("kdialog"):
        r = subprocess.run(["kdialog", "--title", TITLE, "--getexistingdirectory", start], capture_output=True, text=True)
        return r.stdout.strip() or None
    if shutil.which("yad"):
        r = subprocess.run(["yad", "--file", "--directory", "--title", TITLE, "--filename", start], capture_output=True, text=True)
        return r.stdout.strip() or None
    return _tk(initial)


def choose_folder(initial=None):
    initial = _initial(initial)
    if os.name == "nt":
        try:
            return _tk(initial)
        except Exception:
            return _powershell(initial)
    if sys.platform == "darwin":
        return _osascript(initial)
    return _linux(initial)
