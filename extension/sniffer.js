/* Media sniffer: watches network traffic and records .m3u8 (HLS), .ts and .mp4
   media per tab, so the popup can offer them for download on any site. */
var Sniffer = (function () {
  const tabs = new Map();      // tabId -> { items: Map(url -> item), children: Set(url), segDirs: Set(dir) }
  const reqHeaders = new Map(); // requestId -> picked request headers
  const MAX_ITEMS = 400;
  const SKIP_HOSTS = /(^|\.)(googlevideo\.com|ytimg\.com|doubleclick\.net|googlesyndication\.com|google-analytics\.com)$/i;
  const KEEP = ["referer", "origin", "cookie", "user-agent", "authorization"];
  let nextId = 1;

  function tab(tabId) {
    let t = tabs.get(tabId);
    if (!t) { t = { items: new Map(), children: new Set(), segDirs: new Set() }; tabs.set(tabId, t); }
    return t;
  }

  function dirOf(url) {
    try { const u = new URL(url); return u.origin + u.pathname.replace(/[^/]*$/, ""); } catch (e) { return ""; }
  }

  function classify(url, ctype) {
    let u;
    try { u = new URL(url); } catch (e) { return null; }
    if (!/^https?:$/.test(u.protocol) || SKIP_HOSTS.test(u.hostname)) return null;
    const p = u.pathname.toLowerCase();
    let q = "";
    try { q = decodeURIComponent(u.search).toLowerCase(); } catch (e) { q = u.search.toLowerCase(); }
    const ext = re => re.test(p) || new RegExp(re.source.replace("$", "(?:$|[&?#])")).test(q);
    ctype = (ctype || "").toLowerCase().split(";")[0].trim();
    if (ext(/\.m3u8$/) || /mpegurl/.test(ctype)) return "m3u8";
    if (ext(/\.ts$/) || ctype === "video/mp2t") return "ts";
    if (ext(/\.(mp4|m4v)$/) || ctype === "video/mp4") return "mp4";
    return null;
  }

  function header(list, name) {
    const h = (list || []).find(x => x.name.toLowerCase() === name);
    return h ? h.value : null;
  }

  function sizeFrom(resp, status) {
    const cr = header(resp, "content-range");
    if (cr) { const m = cr.match(/\/(\d+)\s*$/); if (m) return +m[1]; }
    const cl = header(resp, "content-length");
    return status === 200 && cl ? +cl : null;
  }

  function badge(tabId) {
    const n = list(tabId).length;
    YTDL.action().setBadgeText({ tabId, text: n ? String(n) : null }).catch(() => {});
    if (n) YTDL.action().setBadgeBackgroundColor({ tabId, color: "#1a73e8" }).catch(() => {});
  }

  // Read the playlist to learn qualities / duration / which other URLs belong to it.
  async function inspectPlaylist(tabId, item) {
    try {
      const r = await fetch(item.url, { credentials: "include", cache: "force-cache" });
      if (!r.ok) return;
      const text = await r.text();
      if (!/^#EXTM3U/.test(text.trim())) return;
      const t = tab(tabId);
      const lines = text.split(/\r?\n/);
      const abs = s => { try { return new URL(s, item.url).href; } catch (e) { return null; } };
      if (/#EXT-X-STREAM-INF/.test(text)) {
        item.master = true;
        item.variants = [];
        for (let i = 0; i < lines.length; i++) {
          const l = lines[i];
          const uriAttr = l.match(/URI="([^"]+)"/);
          if (/^#EXT-X-(MEDIA|I-FRAME-STREAM-INF)/.test(l) && uriAttr) { const a = abs(uriAttr[1]); if (a) t.children.add(a); }
          if (!/^#EXT-X-STREAM-INF/.test(l)) continue;
          let j = i + 1;
          while (j < lines.length && (!lines[j].trim() || lines[j].startsWith("#"))) j++;
          const url = abs((lines[j] || "").trim());
          if (!url) continue;
          t.children.add(url);
          const res = l.match(/RESOLUTION=(\d+)x(\d+)/);
          const bw = l.match(/[^-]BANDWIDTH=(\d+)/);
          const h = res ? +res[2] : 0;
          item.variants.push({ url, height: h, bandwidth: bw ? +bw[1] : 0 });
        }
        item.variants.sort((a, b) => b.height - a.height || b.bandwidth - a.bandwidth);
        // hide variant playlists already recorded
      } else {
        let dur = 0, segs = 0;
        for (const l of lines) {
          const m = l.match(/^#EXTINF:([\d.]+)/);
          if (m) { dur += +m[1]; segs++; }
          else if (l && !l.startsWith("#")) { const a = abs(l.trim()); if (a) t.segDirs.add(dirOf(a)); }
          const map = l.match(/^#EXT-X-MAP:.*URI="([^"]+)"/);
          if (map) { const a = abs(map[1]); if (a) t.segDirs.add(dirOf(a)); }
        }
        item.duration = dur;
        item.segments = segs;
        item.live = !/#EXT-X-ENDLIST/.test(text);
      }
      if (/#EXT-X-(SESSION-)?KEY:[^\n]*(SAMPLE-AES|KEYFORMAT="(?!identity)[^"]*")/i.test(text)) item.drm = true;
      badge(tabId);
      persist();
    } catch (e) { /* best effort */ }
  }

  function add(tabId, url, kind, size, headers) {
    const t = tab(tabId);
    const old = t.items.get(url);
    if (old) {
      if (size && !old.size) old.size = size;
      if (headers && !old.headers) old.headers = headers;
      return;
    }
    if (t.items.size >= MAX_ITEMS) return;
    const item = { id: nextId++, kind, url, size, headers: headers || null, time: Date.now() };
    t.items.set(url, item);
    if (kind === "m3u8") { t.segDirs.add(dirOf(url)); inspectPlaylist(tabId, item); }
    badge(tabId);
    persist();
  }

  /** Items worth showing: playlist children, HLS segments and fMP4 parts are hidden. */
  function list(tabId) {
    const t = tabs.get(tabId);
    if (!t) return [];
    const hasHls = [...t.items.values()].some(i => i.kind === "m3u8");
    const out = [];
    const tsGroups = new Map();
    for (const i of t.items.values()) {
      if (i.kind === "m3u8") {
        if (!t.children.has(i.url)) out.push(i);
      } else if (i.kind === "ts") {
        if (hasHls || t.segDirs.has(dirOf(i.url))) continue;
        // group numbered segments (seg-1.ts, seg-2.ts ...) into one entry
        let key;
        try { const u = new URL(i.url); key = dirOf(i.url) + u.pathname.split("/").pop().replace(/\d+/g, "#"); } catch (e) { key = i.url; }
        if (!tsGroups.has(key)) tsGroups.set(key, []);
        tsGroups.get(key).push(i);
      } else if (i.kind === "mp4") {
        if (t.segDirs.has(dirOf(i.url))) continue;
        if (i.size && i.size < 300 * 1024) continue; // tiny = init segment / ad pixel
        out.push(i);
      }
    }
    for (const g of tsGroups.values()) {
      if (g.length === 1) { out.push(g[0]); continue; }
      const num = s => { const m = new URL(s.url).pathname.match(/(\d+)(?!.*\d)/); return m ? +m[1] : 0; };
      g.sort((a, b) => num(a) - num(b));
      out.push({
        id: "g" + g[0].id, kind: "tsgroup", url: g[0].url, urls: g.map(x => x.url),
        headers: g[0].headers, time: g[0].time,
        size: g.every(x => x.size) ? g.reduce((s, x) => s + x.size, 0) : null
      });
    }
    return out.sort((a, b) => a.time - b.time);
  }

  // ---- persistence (Chromium MV3 service worker can be stopped at any time)
  const store = browser.storage && browser.storage.session;
  let saveTimer = null;
  function persist() {
    if (!store || saveTimer) return;
    saveTimer = setTimeout(() => {
      saveTimer = null;
      const data = {};
      for (const [id, t] of tabs) data[id] = { items: [...t.items.values()], children: [...t.children], segDirs: [...t.segDirs] };
      Promise.resolve().then(() => store.set({ sniffer: { nextId, tabs: data } })).catch(() => {});
    }, 300);
  }
  const ready = !store ? Promise.resolve() : Promise.resolve().then(() => store.get("sniffer")).then(r => {
    const s = r && r.sniffer;
    if (!s) return;
    nextId = Math.max(nextId, s.nextId || 1);
    for (const [id, t] of Object.entries(s.tabs || {})) {
      if (tabs.has(+id)) continue;
      tabs.set(+id, { items: new Map(t.items.map(i => [i.url, i])), children: new Set(t.children), segDirs: new Set(t.segDirs) });
    }
  }).catch(() => {});

  function clear(tabId) {
    tabs.delete(tabId);
    persist();
    YTDL.action().setBadgeText({ tabId, text: null }).catch(() => {});
  }

  const filter = { urls: ["<all_urls>"] };
  // Chromium hides Cookie / Referer / Origin from webRequest unless "extraHeaders" is asked for;
  // Firefox rejects that value, so add it only where the browser defines it.
  const EXTRA_SPEC = spec => {
    const o = browser.webRequest.OnBeforeSendHeadersOptions;
    return o && Object.values(o).includes("extraHeaders") ? spec.concat("extraHeaders") : spec;
  };

  browser.webRequest.onBeforeRequest.addListener(d => {
    if (d.type === "main_frame" && d.tabId >= 0) clear(d.tabId);
  }, { urls: ["<all_urls>"], types: ["main_frame"] });

  browser.webRequest.onBeforeSendHeaders.addListener(d => {
    if (d.tabId < 0 || d.type === "main_frame" || d.type === "image" || d.type === "stylesheet" || d.type === "font") return;
    const picked = {};
    for (const h of d.requestHeaders || []) {
      const n = h.name.toLowerCase();
      if (KEEP.includes(n)) picked[h.name] = h.value;
    }
    reqHeaders.set(d.requestId, picked);
    if (reqHeaders.size > 2000) reqHeaders.delete(reqHeaders.keys().next().value);
  }, filter, EXTRA_SPEC(["requestHeaders"]));

  browser.webRequest.onHeadersReceived.addListener(d => {
    const hdrs = reqHeaders.get(d.requestId);
    reqHeaders.delete(d.requestId);
    if (d.tabId < 0 || d.statusCode >= 400 || d.type === "main_frame") return;
    const kind = classify(d.url, header(d.responseHeaders, "content-type"));
    if (!kind) return;
    add(d.tabId, d.url, kind, sizeFrom(d.responseHeaders, d.statusCode), hdrs);
  }, filter, ["responseHeaders"]);

  browser.webRequest.onErrorOccurred.addListener(d => reqHeaders.delete(d.requestId), filter);
  browser.tabs.onRemoved.addListener(clear);

  return { list, clear, classify, ready };
})();
