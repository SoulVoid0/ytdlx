/* Content script: injects the Download button + format panel on YouTube. */
(function () {
  if (window.__ytdlInjected) return;
  window.__ytdlInjected = true;

  const { fmtBytes, fmtTime, videoUrlFrom, getSettings, saveSettings } = YTDL;

  let settings = null;
  let host = null, root = null;          // shadow host for panel + floating button
  let panelOpen = false;
  let state = { url: null, data: null, loading: false, tab: "video", filter: "all", jobs: new Map(),
                subs: [], clipStart: "", clipEnd: "", rawAddAudio: true };

  // ------------------------------------------------------------------ styles
  const CSS = `
  :host { all: initial; }
  * { box-sizing: border-box; font-family: "Roboto", "Segoe UI", system-ui, sans-serif; }
  .fab { position: fixed; right: 20px; bottom: 20px; z-index: 2147483000; width: 52px; height: 52px; border-radius: 50%;
    border: 0; background: #e62117; color: #fff; cursor: pointer; box-shadow: 0 4px 14px rgba(0,0,0,.35);
    display: flex; align-items: center; justify-content: center; transition: transform .15s; }
  .fab:hover { transform: scale(1.07); }
  .fab svg { width: 26px; height: 26px; }
  .fab.hidden { display: none; }
  .panel { position: fixed; top: 64px; right: 16px; z-index: 2147483001; width: 440px; max-width: calc(100vw - 32px);
    max-height: calc(100vh - 84px); display: flex; flex-direction: column; background: var(--bg); color: var(--fg);
    border: 1px solid var(--line); border-radius: 14px; box-shadow: 0 12px 40px rgba(0,0,0,.45); overflow: hidden; font-size: 13px; }
  .panel.hidden { display: none; }
  .light { --bg:#fff; --bg2:#f2f2f2; --bg3:#e5e5e5; --fg:#0f0f0f; --mut:#606060; --line:#e0e0e0; --acc:#e62117; --ok:#2ba640; --warn:#b26a00; }
  .dark  { --bg:#212121; --bg2:#2c2c2c; --bg3:#3a3a3a; --fg:#f1f1f1; --mut:#aaa; --line:#3d3d3d; --acc:#ff4e45; --ok:#3ecf5c; --warn:#ffb74d; }
  .head { display: flex; gap: 10px; padding: 12px; border-bottom: 1px solid var(--line); align-items: flex-start; }
  .head img { width: 96px; height: 54px; object-fit: cover; border-radius: 6px; background: var(--bg3); flex: none; }
  .head .t { flex: 1; min-width: 0; }
  .head .title { font-weight: 600; font-size: 14px; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .head .sub { color: var(--mut); margin-top: 3px; font-size: 12px; }
  .x { background: none; border: 0; color: var(--mut); font-size: 20px; cursor: pointer; line-height: 1; padding: 2px 6px; border-radius: 6px; }
  .x:hover { background: var(--bg2); color: var(--fg); }
  .tabs { display: flex; gap: 2px; padding: 6px 8px 0; border-bottom: 1px solid var(--line); }
  .tab { background: none; border: 0; color: var(--mut); padding: 8px 12px; cursor: pointer; font-size: 13px; font-weight: 500; border-bottom: 2px solid transparent; }
  .tab.on { color: var(--fg); border-color: var(--acc); }
  .body { overflow-y: auto; flex: 1; padding: 6px 0; }
  .chips { display: flex; gap: 6px; padding: 4px 12px 8px; flex-wrap: wrap; }
  .chip { background: var(--bg2); border: 1px solid var(--line); color: var(--fg); padding: 4px 10px; border-radius: 999px; cursor: pointer; font-size: 12px; }
  .chip.on { background: var(--fg); color: var(--bg); border-color: var(--fg); }
  .row { display: flex; align-items: center; gap: 10px; padding: 7px 12px; }
  .row:hover { background: var(--bg2); }
  .q { width: 74px; flex: none; }
  .q b { font-size: 14px; display: block; }
  .q small { color: var(--mut); font-size: 11px; }
  .meta { flex: 1; min-width: 0; color: var(--mut); font-size: 12px; line-height: 1.35; }
  .badge { display: inline-block; font-size: 10.5px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-right: 4px; color: #fff; text-transform: uppercase; }
  .b-mp4 { background: #1565c0; } .b-webm { background: #6a1b9a; } .b-audio { background: #00897b; } .b-other { background: #616161; } .b-hdr { background: #f57f17; }
  .dl { flex: none; background: var(--acc); color: #fff; border: 0; border-radius: 999px; padding: 6px 14px; font-weight: 600; cursor: pointer; font-size: 12px; }
  .dl:hover { filter: brightness(1.1); }
  .dl:disabled { background: var(--bg3); color: var(--mut); cursor: not-allowed; }
  .btn { background: var(--bg2); color: var(--fg); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; cursor: pointer; font-size: 12px; }
  .btn:hover { background: var(--bg3); }
  .msg { margin: 10px 12px; padding: 10px 12px; border-radius: 8px; background: var(--bg2); line-height: 1.45; }
  .msg.err { border-left: 3px solid var(--acc); }
  .msg.warn { border-left: 3px solid var(--warn); }
  .msg ul { margin: 6px 0 0; padding-left: 18px; }
  .spin { display: inline-block; width: 16px; height: 16px; border: 2px solid var(--bg3); border-top-color: var(--acc); border-radius: 50%; animation: s .8s linear infinite; vertical-align: -3px; margin-right: 8px; }
  @keyframes s { to { transform: rotate(360deg); } }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 5px 6px; border-bottom: 1px solid var(--line); white-space: nowrap; }
  th { color: var(--mut); font-weight: 500; position: sticky; top: 0; background: var(--bg); }
  tr.click { cursor: pointer; } tr.click:hover td { background: var(--bg2); }
  .sec { padding: 8px 12px; }
  .sec h4 { margin: 4px 0 8px; font-size: 13px; }
  .sec label { display: flex; align-items: center; gap: 8px; margin: 6px 0; color: var(--fg); }
  .sec input[type=text], .sec select { background: var(--bg2); color: var(--fg); border: 1px solid var(--line); border-radius: 6px; padding: 5px 8px; font-size: 12px; }
  .sec select[multiple] { width: 100%; min-height: 90px; }
  .hint { color: var(--mut); font-size: 11.5px; line-height: 1.4; }
  .jobs { border-top: 1px solid var(--line); max-height: 34%; overflow-y: auto; flex: none; }
  .jobs:empty { display: none; }
  .job { padding: 8px 12px; border-bottom: 1px solid var(--line); }
  .job:last-child { border-bottom: 0; }
  .job .l1 { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
  .job .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }
  .job .st { color: var(--mut); font-size: 11.5px; margin-top: 3px; }
  .job .err { color: var(--acc); font-size: 12px; margin-top: 3px; white-space: pre-wrap; word-break: break-word; }
  .bar { height: 4px; background: var(--bg3); border-radius: 2px; margin-top: 5px; overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--acc); transition: width .3s; }
  .bar.done i { background: var(--ok); }
  .bar.ind i { width: 30% !important; animation: ind 1.2s ease-in-out infinite; }
  @keyframes ind { 0% { margin-left: -30%; } 100% { margin-left: 100%; } }
  .foot { display: flex; gap: 6px; padding: 8px 12px; border-top: 1px solid var(--line); align-items: center; flex: none; }
  .foot .sp { flex: 1; color: var(--mut); font-size: 11px; }
  a { color: var(--acc); cursor: pointer; }
  `;

  function dlIcon() {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    for (const [k, v] of Object.entries({ fill: "none", stroke: "currentColor", "stroke-width": "2.4", "stroke-linecap": "round", "stroke-linejoin": "round", width: "100%", height: "100%" })) svg.setAttribute(k, v);
    for (const d of ["M12 4v11", "M7 11l5 5 5-5", "M5 20h14"]) {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("d", d);
      svg.append(p);
    }
    return svg;
  }

  // ------------------------------------------------------------------ helpers
  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(String(k)));
    return e;
  }
  const isDark = () => document.documentElement.hasAttribute("dark") ||
    (!document.documentElement.hasAttribute("light") && matchMedia("(prefers-color-scheme: dark)").matches);
  const $ = sel => root && root.querySelector(sel);

  // ------------------------------------------------------------------ shadow host
  function ensureHost() {
    if (host && document.documentElement.contains(host)) return;
    host = el("div", { id: "ytdl-helper-root" });
    root = host.attachShadow({ mode: "open" });
    root.append(el("style", null, CSS));
    const fab = el("button", { class: "fab hidden", title: "Download this video", onclick: togglePanel }, dlIcon());
    const panel = el("div", { class: "panel hidden" });
    root.append(fab, panel);
    document.documentElement.append(host);
  }

  // ------------------------------------------------------------------ in-page button next to Like/Share
  function injectBarButton() {
    if (!location.pathname.startsWith("/watch")) return false;
    if (document.getElementById("ytdl-bar-btn")) return true;
    const bar = document.querySelector("ytd-watch-metadata #top-level-buttons-computed") ||
                document.querySelector("#actions #top-level-buttons-computed") ||
                document.querySelector("ytd-watch-metadata #actions-inner #menu");
    if (!bar) return false;
    const b = document.createElement("button");
    b.id = "ytdl-bar-btn";
    b.title = "Download (yt-dlp)";
    const ic = document.createElement("span");
    ic.style.cssText = "display:inline-flex;width:20px;height:20px";
    ic.append(dlIcon());
    const tx = document.createElement("span");
    tx.textContent = "Download";
    b.append(ic, tx);
    Object.assign(b.style, {
      display: "inline-flex", alignItems: "center", gap: "6px", height: "36px", padding: "0 14px 0 12px",
      marginLeft: "8px", border: "0", borderRadius: "18px", cursor: "pointer", font: "500 14px Roboto, Arial, sans-serif",
      background: "#e62117", color: "#fff", whiteSpace: "nowrap", flex: "none"
    });
    b.addEventListener("click", e => { e.stopPropagation(); togglePanel(); });
    bar.prepend(b);
    return true;
  }

  function refreshLaunchers() {
    ensureHost();
    const url = videoUrlFrom(location.href);
    const fab = $(".fab");
    const inBar = url && injectBarButton();
    fab.classList.toggle("hidden", !url || inBar || !settings.showFloatingButton);
    if (!url) {
      const b = document.getElementById("ytdl-bar-btn");
      if (b) b.remove();
      if (panelOpen) closePanel();
    }
    if (url !== state.url) {
      state.url = url;
      state.data = null;
      if (panelOpen && url) load();
    }
  }

  // ------------------------------------------------------------------ panel
  function togglePanel() { panelOpen ? closePanel() : openPanel(); }
  function closePanel() { panelOpen = false; const p = $(".panel"); if (p) p.classList.add("hidden"); }
  function openPanel() {
    ensureHost();
    state.url = videoUrlFrom(location.href);
    if (!state.url) return;
    panelOpen = true;
    $(".panel").classList.remove("hidden");
    if (!state.data || state.data.url !== state.url) load(); else render();
  }

  async function load(refresh) {
    const url = state.url;
    state.loading = true; state.data = null; render();
    const data = await browser.runtime.sendMessage({ type: "formats", url, refresh: !!refresh });
    if (url !== state.url) return;                 // navigated away meanwhile
    state.loading = false;
    state.data = Object.assign({ url }, data || { ok: false, error: "No response from the extension background." });
    render();
  }

  function render() {
    const p = $(".panel");
    if (!p) return;
    p.className = "panel " + (isDark() ? "dark" : "light") + (panelOpen ? "" : " hidden");
    p.textContent = "";
    const d = state.data;

    // header
    const pageTitle = (document.querySelector("ytd-watch-metadata h1") || {}).textContent || document.title.replace(/ - YouTube$/, "");
    p.append(el("div", { class: "head" },
      d && d.thumbnail ? el("img", { src: d.thumbnail, alt: "" }) : null,
      el("div", { class: "t" },
        el("div", { class: "title" }, (d && d.title) || pageTitle.trim()),
        el("div", { class: "sub" }, d && d.ok ? [d.uploader, fmtTime(d.duration)].filter(Boolean).join(" · ") : "")),
      el("button", { class: "x", title: "Close", onclick: closePanel }, "×")));

    if (state.loading) {
      p.append(el("div", { class: "msg" }, el("span", { class: "spin" }), "Asking yt-dlp for available formats…"));
    } else if (d && !d.ok) {
      p.append(errorBox(d.error, d.hints, true));
    } else if (d && d.ok) {
      const tabs = [["video", "Video"], ["audio", "Audio"], ["all", "All formats"], ["extras", "Subs & more"]];
      p.append(el("div", { class: "tabs" }, tabs.map(([k, n]) =>
        el("button", { class: "tab" + (state.tab === k ? " on" : ""), onclick: () => { state.tab = k; render(); } }, n))));
      const body = el("div", { class: "body" });
      if (!d.ffmpeg) body.append(el("div", { class: "msg warn" },
        el("b", null, "ffmpeg not found. "), "Only single-file formats (usually 360p) and raw audio will work. Install ffmpeg (see README) or set its path in ",
        el("a", { onclick: () => browser.runtime.sendMessage({ type: "openOptions" }) }, "Settings"), "."));
      if (d.isLive) body.append(el("div", { class: "msg warn" }, "This is a live stream. Downloading records from the start and may run until the stream ends."));
      ({ video: renderVideo, audio: renderAudio, all: renderAll, extras: renderExtras })[state.tab](body, d);
      p.append(body);
    }

    // jobs for this video
    const jobsBox = el("div", { class: "jobs" });
    for (const j of [...state.jobs.values()].reverse()) jobsBox.append(renderJob(j));
    p.append(jobsBox);

    p.append(el("div", { class: "foot" },
      el("button", { class: "btn", title: "Re-fetch formats", onclick: () => load(true) }, "↻ Refresh"),
      el("button", { class: "btn", title: "Update yt-dlp (fixes most breakages after YouTube changes)", onclick: updateYtdlp }, "Update yt-dlp"),
      el("button", { class: "btn", onclick: () => browser.runtime.sendMessage({ type: "reveal" }) }, "Open folder"),
      el("span", { class: "sp" }),
      el("button", { class: "btn", onclick: () => browser.runtime.sendMessage({ type: "openOptions" }) }, "⚙")));
  }

  function errorBox(error, hints, withRetry) {
    return el("div", { class: "msg err" },
      el("b", null, "Couldn't get formats"), el("br"), error || "Unknown error",
      hints && hints.length ? el("ul", null, hints.map(h => el("li", null, h))) : null,
      withRetry ? el("div", { style: "margin-top:8px" }, el("button", { class: "btn", onclick: () => load(true) }, "Try again")) : null);
  }

  function clipFields() {
    const o = {};
    if (state.clipStart) o.start = state.clipStart;
    if (state.clipEnd) o.end = state.clipEnd;
    return o;
  }

  function renderVideo(body, d) {
    const filters = [["all", "All"], ["mp4", "MP4"], ["webm", "WebM"]];
    body.append(el("div", { class: "chips" }, filters.map(([k, n]) =>
      el("button", { class: "chip" + (state.filter === k ? " on" : ""), onclick: () => { state.filter = k; render(); } }, n))));
    let list = d.video.filter(v => state.filter === "all" || v.container === state.filter);
    if (!list.length) body.append(el("div", { class: "msg" }, "No video formats match."));
    // "best" shortcut
    if (state.filter === "all" && d.video.length) {
      body.append(el("div", { class: "row" },
        el("div", { class: "q" }, el("b", null, "Best"), el("small", null, "auto")),
        el("div", { class: "meta" }, el("span", { class: "badge b-other" }, "MKV"), "Highest quality any codec (incl. 4K/8K, HDR)"),
        el("button", { class: "dl", disabled: !d.ffmpeg, onclick: () => download({ kind: "video", format: "bv*+ba/b", container: "mkv", label: "Best (MKV)" }) }, "Download")));
    }
    for (const v of list) {
      const meta = [v.vcodec + (v.acodec ? " + " + v.acodec : ""), v.fps ? Math.round(v.fps) + " fps" : null, v.size ? "~" + fmtBytes(v.size) : null].filter(Boolean).join(" · ");
      body.append(el("div", { class: "row" },
        el("div", { class: "q" }, el("b", null, v.label), el("small", null, v.tag || "")),
        el("div", { class: "meta" },
          el("span", { class: "badge " + (v.container === "mp4" ? "b-mp4" : v.container === "webm" ? "b-webm" : "b-other") }, v.container),
          v.hdr ? el("span", { class: "badge b-hdr" }, "HDR") : null, meta),
        el("button", { class: "dl", disabled: v.needsFfmpeg && !d.ffmpeg,
          onclick: () => download({ kind: "video", format: v.format, container: v.container, label: `${v.label} ${v.container.toUpperCase()}` }) }, "Download")));
    }
  }

  function renderAudio(body, d) {
    if (!d.audio.length) body.append(el("div", { class: "msg" }, "No audio streams found."));
    for (const a of d.audio) {
      body.append(el("div", { class: "row" },
        el("div", { class: "q" }, el("b", null, a.label)),
        el("div", { class: "meta" }, el("span", { class: "badge b-audio" }, a.codec || "raw"), a.detail, a.size ? " · ~" + fmtBytes(a.size) : ""),
        el("button", { class: "dl", disabled: a.needsFfmpeg && !d.ffmpeg,
          onclick: () => download({ kind: "audio", codec: a.codec, quality: a.quality, format: a.format, label: `${a.label} ${a.detail.split(",")[0]}` }) }, "Download")));
    }
  }

  function renderAll(body, d) {
    body.append(el("div", { class: "sec" },
      el("label", null, el("input", { type: "checkbox", checked: state.rawAddAudio, onchange: e => { state.rawAddAudio = e.target.checked; } }),
        "Add best audio to “video only” streams (needs ffmpeg)"),
      el("div", { class: "hint" }, "Click any row to download that exact stream (format ID as reported by YouTube).")));
    const t = el("table", null, el("tr", null, ["ID", "Ext", "Type", "Resolution", "FPS", "Codecs", "Bitrate", "Size"].map(h => el("th", null, h))));
    const sorted = [...d.raw].sort((a, b) => (a.kind > b.kind ? 1 : a.kind < b.kind ? -1 : (b.tbr || 0) - (a.tbr || 0)));
    for (const f of sorted) {
      t.append(el("tr", {
        class: "click", title: f.note + (f.lang ? " · " + f.lang : "") + " · " + (f.protocol || ""),
        onclick: () => {
          const merge = f.kind === "video only" && state.rawAddAudio && d.ffmpeg;
          download({ kind: "raw", format: merge ? `${f.id}+ba` : f.id, container: merge ? (f.ext === "webm" ? "webm" : f.ext === "mp4" ? "mp4" : "mkv") : undefined,
                     label: `#${f.id} ${f.ext} ${f.res}` });
        }
      },
        el("td", null, f.id), el("td", null, f.ext), el("td", null, f.kind), el("td", null, f.res),
        el("td", null, f.fps ? Math.round(f.fps) : ""), el("td", null, [f.vcodec, f.acodec].filter(Boolean).join("+")),
        el("td", null, f.tbr ? Math.round(f.tbr) + "k" : ""), el("td", null, f.size ? fmtBytes(f.size) : "")));
    }
    body.append(el("div", { style: "padding:0 8px" }, t));
  }

  function renderExtras(body, d) {
    const langs = [...d.subtitles.map(l => [l, l]), ...d.autoSubtitles.filter(l => !d.subtitles.includes(l)).map(l => [l, l + " (auto)"])];
    const sel = el("select", { multiple: true, onchange: e => { state.subs = [...e.target.selectedOptions].map(o => o.value); } },
      langs.map(([v, n]) => el("option", { value: v, selected: state.subs.includes(v) }, n)));
    const fmt = el("select", null, ["srt", "vtt", "ass", "lrc"].map(f => el("option", { value: f }, f.toUpperCase())));

    body.append(
      el("div", { class: "sec" },
        el("h4", null, "Subtitles"),
        langs.length ? sel : el("div", { class: "hint" }, "No subtitles available for this video."),
        langs.length ? el("div", { class: "hint", style: "margin:4px 0 8px" }, "Ctrl/Cmd-click to pick several. Selected languages are also embedded into video downloads (MP4/WebM/MKV).") : null,
        langs.length ? el("div", null, "Save as ", fmt, " ",
          el("button", { class: "dl",
            onclick: () => download({ kind: "subs", subtitles: state.subs.length ? state.subs : ["en.*", "en"], subFormat: fmt.value, label: "Subtitles " + fmt.value.toUpperCase() }) }, "Download subtitles")) : null),
      el("div", { class: "sec" },
        el("h4", null, "Thumbnail"),
        el("button", { class: "dl", onclick: () => download({ kind: "thumbnail", label: "Thumbnail" }) }, "Download thumbnail (JPG)")),
      el("div", { class: "sec" },
        el("h4", null, "Cut a clip (applies to Video and Audio downloads)"),
        el("label", null, "Start", el("input", { type: "text", placeholder: "e.g. 1:23", size: 8, value: state.clipStart, oninput: e => { state.clipStart = e.target.value.trim(); } }),
          "End", el("input", { type: "text", placeholder: "e.g. 2:45", size: 8, value: state.clipEnd, oninput: e => { state.clipEnd = e.target.value.trim(); } })),
        el("div", { class: "hint" }, "Leave empty for the whole video. Cutting re-encodes around the cut points, so it is slower.")),
      el("div", { class: "sec" },
        el("h4", null, "Options"),
        el("label", null, el("input", { type: "checkbox", checked: settings.embedThumbnail, onchange: e => saveSettings({ embedThumbnail: e.target.checked }).then(s => settings = s) }), "Embed thumbnail as cover art"),
        el("label", null, el("input", { type: "checkbox", checked: settings.embedMetadata, onchange: e => saveSettings({ embedMetadata: e.target.checked }).then(s => settings = s) }), "Embed title/artist/chapters metadata"),
        el("div", { style: "margin:6px 0" }, "Save to: ", el("b", { title: settings.downloadDir || "" }, settings.downloadDir || "Downloads folder"), " ",
          el("button", { class: "btn", onclick: async () => {
            const r = await browser.runtime.sendMessage({ type: "pickFolder", save: true });
            if (r && r.path) { settings.downloadDir = r.path; render(); } else if (r && r.error) alert(r.error);
          } }, "Change…")),
        el("label", null, el("input", { type: "checkbox", checked: settings.askWhere, onchange: e => saveSettings({ askWhere: e.target.checked }).then(s => settings = s) }), "Ask where to save every time"),
        el("div", { class: "hint" }, "Save folder, filename pattern, cookies and more are in ",
          el("a", { onclick: () => browser.runtime.sendMessage({ type: "openOptions" }) }, "Settings"), ".")));
  }

  function renderJob(j) {
    const pct = j.percent != null ? Math.max(0, Math.min(100, j.percent)) : null;
    let st = "";
    if (j.state === "running") {
      if (j.stage === "downloading") st = [pct != null ? pct.toFixed(1) + "%" : "", j.downloaded ? fmtBytes(j.downloaded) + (j.total ? " / " + fmtBytes(j.total) : "") : "",
        j.speed ? fmtBytes(j.speed) + "/s" : "", j.eta != null ? "ETA " + fmtTime(j.eta) : ""].filter(Boolean).join(" · ");
      else if (j.stage === "processing") st = "Processing (" + (j.detail || "ffmpeg") + ")…";
      else if (j.stage === "downloaded") st = "Downloaded part, continuing…";
      else st = "Starting…";
    } else if (j.state === "done") st = "Saved" + (j.path ? ": " + j.path : "");
    else if (j.state === "cancelled") st = "Cancelled";
    const indeterminate = j.state === "running" && (j.stage === "processing" || j.stage === "starting" || pct == null);
    return el("div", { class: "job" },
      el("div", { class: "l1" },
        el("span", { class: "nm", title: j.title }, j.label),
        j.state === "running" ? el("button", { class: "btn", onclick: () => browser.runtime.sendMessage({ type: "cancel", id: j.id }) }, "Cancel") :
        j.state === "done" ? el("button", { class: "btn", onclick: () => browser.runtime.sendMessage({ type: "reveal", path: j.path || j.dir }) }, "Show") : null),
      j.state === "running" || j.state === "done" ? el("div", { class: "bar" + (j.state === "done" ? " done" : "") + (indeterminate ? " ind" : "") },
        el("i", { style: `width:${j.state === "done" ? 100 : pct || 0}%` })) : null,
      st ? el("div", { class: "st" }, st) : null,
      j.state === "error" ? el("div", { class: "err" }, j.error + (j.hints && j.hints.length ? "\n• " + j.hints.join("\n• ") : "")) : null);
  }

  async function download(req) {
    const s = settings;
    const d = state.data;
    const payload = Object.assign({
      type: "download", url: state.url, title: d && d.title,
      embedThumbnail: s.embedThumbnail, embedMetadata: s.embedMetadata,
      subtitles: req.kind === "video" ? state.subs : undefined
    }, req.kind === "video" || req.kind === "audio" || req.kind === "raw" ? clipFields() : {}, req);
    const job = await browser.runtime.sendMessage(payload);
    if (job && job.id != null) { state.jobs.set(job.id, job); render(); }
    else if (job && job.error) alert(job.error);
  }

  async function updateYtdlp(e) {
    const b = e.target;
    b.disabled = true; b.textContent = "Updating…";
    const r = await browser.runtime.sendMessage({ type: "update" });
    b.disabled = false;
    b.textContent = r && r.ok ? "yt-dlp " + (r.ytdlp || "updated") : "Update failed";
    if (r && !r.ok) console.warn("[ytdl] update failed", r);
    setTimeout(() => { if (b.isConnected) b.textContent = "Update yt-dlp"; }, 4000);
  }

  // ------------------------------------------------------------------ events
  browser.runtime.onMessage.addListener(msg => {
    if (msg.type === "job" && msg.job) {
      const j = msg.job;
      if (state.jobs.has(j.id) || videoUrlFrom(j.url) === state.url) {
        state.jobs.set(j.id, j);
        if (panelOpen) {
          // update only the jobs area to avoid flicker / losing scroll position
          const box = $(".jobs");
          if (box) { box.textContent = ""; for (const x of [...state.jobs.values()].reverse()) box.append(renderJob(x)); }
          else render();
        }
      }
    } else if (msg.type === "openPanel") {
      openPanel();
    }
  });

  document.addEventListener("keydown", e => { if (e.key === "Escape" && panelOpen) closePanel(); });
  document.addEventListener("yt-navigate-finish", () => setTimeout(refreshLaunchers, 300));
  window.addEventListener("popstate", () => setTimeout(refreshLaunchers, 300));

  // YouTube re-renders its action bar often; re-check cheaply.
  let pending = false;
  new MutationObserver(() => {
    if (pending) return;
    pending = true;
    setTimeout(() => { pending = false; refreshLaunchers(); }, 700);
  }).observe(document.documentElement, { childList: true, subtree: true });

  browser.storage.onChanged.addListener(ch => { if (ch.settings) { settings = Object.assign({}, YTDL.DEFAULTS, ch.settings.newValue); refreshLaunchers(); } });

  getSettings().then(s => {
    settings = s;
    state.tab = s.defaultTab || "video";
    state.filter = s.preferContainer || "all";
    refreshLaunchers();
  });
})();
