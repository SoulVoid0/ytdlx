const $ = id => document.getElementById(id);
const { fmtBytes, fmtTime, videoUrlFrom } = YTDL;

function h(tag, props, ...kids) {
  const e = Object.assign(document.createElement(tag), props || {});
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

let TAB = null;

function nameOf(url) {
  try {
    const p = new URL(url).pathname.split("/").filter(Boolean);
    return decodeURIComponent(p.pop() || url);
  } catch (e) { return url; }
}

function withHeaders(it) {
  const hd = Object.assign({}, it.headers || {});
  const has = n => Object.keys(hd).some(k => k.toLowerCase() === n);
  if (!has("referer") && TAB && /^https?:/.test(TAB.url)) hd["Referer"] = TAB.url;
  if (!has("user-agent")) hd["User-Agent"] = navigator.userAgent;
  return hd;
}

function grab(it, kind, label, extra) {
  const title = (TAB && TAB.title && !/^https?:/.test(TAB.title)) ? TAB.title : nameOf(it.url).replace(/\.[^.]+$/, "");
  return browser.runtime.sendMessage(Object.assign({
    type: "download", kind, url: it.url, urls: it.urls, headers: withHeaders(it),
    title, label, pageUrl: TAB && TAB.url, tabId: TAB && TAB.id
  }, extra || {})).then(() => browser.runtime.sendMessage({ type: "jobs" })).then(renderJobs);
}

function mediaRow(it) {
  const info = [];
  if (it.master) info.push(it.variants.length + " qualities");
  if (it.duration) info.push(fmtTime(it.duration));
  if (it.segments) info.push(it.segments + " segments");
  if (it.kind === "tsgroup") info.push(it.urls.length + " segments seen");
  if (it.size) info.push(fmtBytes(it.size));
  if (it.live) info.push("LIVE");
  const kindTxt = { m3u8: "HLS", ts: "TS", tsgroup: "TS×" + (it.urls || []).length, mp4: "MP4" }[it.kind];
  const acts = h("div", { className: "acts" });
  if (it.kind === "m3u8") {
    let sel = null;
    if (it.master && it.variants.length) {
      sel = h("select");
      sel.append(h("option", { value: "", textContent: "Best quality" }));
      const seen = new Set();
      for (const v of it.variants) {
        if (!v.height || seen.has(v.height)) continue;
        seen.add(v.height);
        sel.append(h("option", { value: v.height, textContent: v.height + "p" + (v.bandwidth ? " · " + (v.bandwidth / 1e6).toFixed(1) + " Mbps" : "") }));
      }
      acts.append(sel);
    }
    acts.append(h("button", { textContent: "Download MP4", onclick: () => {
      const ht = sel && sel.value ? +sel.value : null;
      grab(it, "hls", "HLS → MP4" + (ht ? " " + ht + "p" : ""), { height: ht, container: "mp4" });
    } }));
  } else if (it.kind === "ts") {
    acts.append(h("button", { textContent: "Convert to MP4", onclick: () => grab(it, "file", "TS → MP4", { container: "mp4", srcExt: "ts" }) }),
      h("button", { textContent: "Save .ts", onclick: () => grab(it, "file", "TS", { container: "ts", srcExt: "ts" }) }));
  } else if (it.kind === "tsgroup") {
    acts.append(h("button", { textContent: "Join → MP4", onclick: () => grab(it, "tsjoin", "TS join → MP4", { container: "mp4" }) }),
      h("button", { textContent: "Join → .ts", onclick: () => grab(it, "tsjoin", "TS join", { container: "ts" }) }));
  } else {
    acts.append(h("button", { textContent: "Download MP4", onclick: () => grab(it, "file", "MP4", { container: "mp4", srcExt: /\.m4v(\?|$)/i.test(it.url) ? "m4v" : "mp4" }) }));
  }
  acts.append(h("button", { className: "s", textContent: "Copy URL", onclick: e => {
    navigator.clipboard.writeText(it.url); e.target.textContent = "Copied";
  } }));
  const div = h("div", { className: "m" },
    h("div", { className: "nm", title: it.url }, h("span", { className: "k " + (it.kind === "tsgroup" ? "ts" : it.kind), textContent: kindTxt }), nameOf(it.url)),
    info.length ? h("div", { className: "mut", textContent: info.join(" · ") }) : null,
    it.drm ? h("div", { className: "warn", textContent: "⚠ DRM-protected (SAMPLE-AES/Widevine): will probably fail or be unplayable." }) : null,
    acts);
  return div;
}

async function renderMedia() {
  const box = $("media");
  if (!TAB) return;
  const items = await browser.runtime.sendMessage({ type: "media", tabId: TAB.id });
  const sig = JSON.stringify(items.map(i => [i.id, i.size, i.duration, i.master, (i.urls || []).length]));
  if (sig === renderMedia.sig) return;   // unchanged: keep the user's quality choice
  renderMedia.sig = sig;
  box.textContent = "";
  $("mcount").textContent = items.length ? "(" + items.length + ")" : "";
  if (!items.length) {
    box.append(h("div", { className: "mut", textContent: "No .m3u8 / .ts / .mp4 seen on this tab yet. Start playing the video, then open this menu again (reload the page if it was already playing before the add-on was installed)." }));
    return;
  }
  const rank = { m3u8: 0, mp4: 1, tsgroup: 2, ts: 3 };
  for (const it of items.slice().reverse().sort((a, b) => rank[a.kind] - rank[b.kind])) box.append(mediaRow(it));
}

function pasteGo() {
  const url = $("purl").value.trim();
  if (!/^https?:\/\//i.test(url)) { $("purl").focus(); return; }
  const it = { url, headers: {} };
  const p = (() => { try { return new URL(url).pathname.toLowerCase(); } catch (e) { return ""; } })();
  if (/\.m3u8/.test(url.toLowerCase())) grab(it, "hls", "HLS → MP4", { container: "mp4" });
  else if (/\.ts$/.test(p)) grab(it, "file", "TS → MP4", { container: "mp4" });
  else if (/\.(mp4|m4v)$/.test(p)) grab(it, "file", "MP4", { container: "mp4" });
  else grab(it, "video", "Best → MP4", { format: "bv*+ba/b", container: "mp4" });
  $("purl").value = "";
}

async function init() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  TAB = tab || null;
  renderMedia();
  const page = $("page");
  if (tab && videoUrlFrom(tab.url)) {
    page.append(h("button", {
      textContent: "Show download options for this video",
      onclick: async () => {
        await browser.tabs.sendMessage(tab.id, { type: "openPanel" }).catch(() => {});
        window.close();
      }
    }));
  } else {
    page.append(h("div", { className: "mut", textContent: "YouTube: use the red Download button next to Like/Share. Other sites: play the video and pick it from the list below." }));
  }

  const r = await browser.runtime.sendMessage({ type: "ping" });
  const st = $("status");
  st.textContent = "";
  if (r && r.ok) {
    st.append(
      h("div", { className: "ok", textContent: "✔ Connected (helper " + r.host + ", Python " + r.python + ")" }),
      h("div", { textContent: "yt-dlp: " + r.ytdlp }),
      h("div", { className: r.ffmpeg ? "" : "bad", textContent: "ffmpeg: " + (r.ffmpeg ? r.ffmpeg.replace(/ Copyright.*/, "") : "NOT FOUND (needed for >360p and MP3)") }),
      h("div", { className: r.jsRuntimes.length ? "" : "bad", textContent: "JS runtime: " + (r.jsRuntimes.join(", ") || "NOT FOUND (install Deno)") }),
      await saveRow(r.downloadDir));
    if (verLess(r.host, MIN_HELPER))
      st.append(h("div", { className: "warn", textContent: "⚠ Helper " + r.host + " is older than this add-on (" + browser.runtime.getManifest().version + "). Run install.bat (or install.sh) from the latest release again, then restart the browser." }));
  } else {
    st.append(h("div", { className: "bad", textContent: "✖ " + ((r && r.error) || "Helper not reachable") }));
    for (const x of (r && r.hints) || []) st.append(h("div", { textContent: "• " + x }));
  }
  renderJobs(await browser.runtime.sendMessage({ type: "jobs" }));
}

const MIN_HELPER = "1.3.0";

async function saveRow(dir) {
  const s = await YTDL.getSettings();
  const ask = h("input", { type: "checkbox", checked: !!s.askWhere });
  ask.onchange = () => YTDL.saveSettings({ askWhere: ask.checked });
  const label = h("span", { textContent: "Saving to: " + dir });
  const btn = h("button", { className: "s", textContent: "Change…" });
  // The popup may close when the dialog opens; the background stores the choice either way.
  btn.onclick = () => browser.runtime.sendMessage({ type: "pickFolder", save: true }).then(x => {
    if (x && x.path) label.textContent = "Saving to: " + x.path;
    else if (x && x.error) label.textContent = "⚠ " + x.error;
  });
  return h("div", {},
    h("div", { className: "row" }, label, btn),
    h("label", {}, ask, " Ask where to save every time"));
}

function verLess(a, b) {
  const x = String(a || "0").split(".").map(Number), y = b.split(".").map(Number);
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== y[i]) return (x[i] || 0) < y[i];
  return false;
}

function renderJobs(list) {
  const box = $("jobs");
  box.textContent = "";
  if (!list || !list.length) { box.textContent = "None yet."; return; }
  for (const j of list) {
    const pct = j.state === "done" ? 100 : (j.percent || 0);
    let st = j.state === "running" ? (j.stage === "downloading"
      ? [pct.toFixed(1) + "%", j.speed ? fmtBytes(j.speed) + "/s" : "", j.eta != null ? "ETA " + fmtTime(j.eta) : ""].filter(Boolean).join(" · ")
      : j.stage === "processing" ? "Processing…" : "Starting…")
      : j.state === "done" ? "Done" : j.state === "error" ? "Error: " + j.error : "Cancelled";
    const div = h("div", { className: "job" },
      h("div", { className: "nm", textContent: j.title, title: j.title }),
      h("div", { className: "row" }, h("span", { textContent: j.label + " — " + st }),
        j.state === "running" ? h("button", { className: "s", textContent: "Cancel", onclick: () => browser.runtime.sendMessage({ type: "cancel", id: j.id }) })
        : j.state === "done" ? h("button", { className: "s", textContent: "Show", onclick: () => browser.runtime.sendMessage({ type: "reveal", path: j.path || j.dir }) }) : null));
    if (j.state === "running") div.append(h("div", { className: "bar" }, h("i", { style: "width:" + pct + "%" })));
    box.append(div);
  }
}

browser.runtime.onMessage.addListener(m => {
  if (m.type === "job") browser.runtime.sendMessage({ type: "jobs" }).then(renderJobs);
});

$("mclear").onclick = async () => { if (TAB) await browser.runtime.sendMessage({ type: "mediaClear", tabId: TAB.id }); renderMedia(); };
$("pgo").onclick = pasteGo;
$("purl").onkeydown = e => { if (e.key === "Enter") pasteGo(); };
setInterval(renderMedia, 2000);
$("opts").onclick = () => browser.runtime.openOptionsPage();
$("clear").onclick = async () => { await browser.runtime.sendMessage({ type: "clearJobs" }); renderJobs(await browser.runtime.sendMessage({ type: "jobs" })); };
$("upd").onclick = async e => {
  e.target.disabled = true; e.target.textContent = "Updating…";
  const r = await browser.runtime.sendMessage({ type: "update" });
  e.target.disabled = false;
  e.target.textContent = r && r.ok ? "Now " + r.ytdlp : "Update failed";
};
init();
