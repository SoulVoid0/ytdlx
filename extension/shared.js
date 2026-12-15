/* Shared helpers (loaded in background, content script, popup, options). */
// Chromium browsers (Chrome, Edge, Brave, Opera, Vivaldi) expose `chrome`; MV3 APIs return promises there.
if (typeof globalThis.browser === "undefined") globalThis.browser = chrome;

var YTDL = (function () {
  function detectBrowser() {
    const ua = (globalThis.navigator && navigator.userAgent) || "";
    if (/Firefox\//.test(ua)) return /LibreWolf/.test(ua) ? "librewolf" : "firefox";
    if (/Edg\//.test(ua)) return "edge";
    if (/OPR\//.test(ua)) return "opera";
    if (/Vivaldi/.test(ua)) return "vivaldi";
    if (globalThis.navigator && navigator.brave) return "brave";
    return "chrome";
  }
  const isFirefox = typeof globalThis.browser !== "undefined" && /Firefox\//.test((globalThis.navigator && navigator.userAgent) || "");
  /** Toolbar button API: `action` (MV3) or `browserAction` (MV2). */
  const action = () => browser.action || browser.browserAction;

  const DEFAULTS = {
    downloadDir: "",            // empty = your Downloads folder
    askWhere: false,            // pick a folder for every download
    filenameTemplate: "%(title)s [%(id)s].%(ext)s",
    useCookies: false,          // pass this browser's cookies to yt-dlp (age-restricted / members-only)
    cookieBrowser: detectBrowser(),
    ffmpegPath: "",
    proxy: "",
    embedThumbnail: true,
    embedMetadata: true,
    defaultTab: "video",
    showFloatingButton: true,
    preferContainer: "all"      // all | mp4 | webm
  };

  async function getSettings() {
    const s = await browser.storage.local.get("settings");
    return Object.assign({}, DEFAULTS, s.settings || {});
  }

  async function saveSettings(patch) {
    const cur = await getSettings();
    const next = Object.assign(cur, patch);
    await browser.storage.local.set({ settings: next });
    return next;
  }

  function fmtBytes(n) {
    if (!n && n !== 0) return "";
    const u = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + " " + u[i];
  }

  function fmtTime(sec) {
    if (sec == null || !isFinite(sec)) return "";
    sec = Math.round(sec);
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
  }

  /** Canonical video URL for the page, or null if not a video page. */
  function videoUrlFrom(href) {
    let u;
    try { u = new URL(href); } catch (e) { return null; }
    if (!/(^|\.)youtube\.com$/.test(u.hostname) && u.hostname !== "youtu.be") return null;
    if (u.hostname === "youtu.be") {
      const id = u.pathname.slice(1, 12);
      return id ? "https://www.youtube.com/watch?v=" + id : null;
    }
    const v = u.searchParams.get("v");
    if (u.pathname === "/watch" && v) return "https://www.youtube.com/watch?v=" + v;
    const m = u.pathname.match(/^\/(shorts|live|embed)\/([\w-]{11})/);
    if (m) return "https://www.youtube.com/watch?v=" + m[2];
    return null;
  }

  return { DEFAULTS, isFirefox, action, getSettings, saveSettings, fmtBytes, fmtTime, videoUrlFrom };
})();
