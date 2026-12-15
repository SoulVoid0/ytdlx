/* Background: talks to the native helper (yt-dlp) and tracks download jobs. */
const HOST = "ytdl_helper";
const jobs = new Map();          // id -> job
const formatCache = new Map();   // url -> {time, data}
let nextId = Date.now();       // unique across service-worker restarts

function nativeError(e) {
  const msg = String((e && e.message) || e);
  const notInstalled = /no such native application|not found|manifest/i.test(msg);
  return {
    ok: false,
    error: notInstalled
      ? "The yt-dlp helper is not installed (or the browser was not restarted after installing it)."
      : msg,
    native: true,
    hints: notInstalled
      ? ["Run the installer in the native-host folder (install.bat on Windows, install.sh on macOS/Linux), then fully restart the browser."]
      : []
  };
}

async function callHost(payload) {
  payload.settings = await YTDL.getSettings();
  try {
    return await browser.runtime.sendNativeMessage(HOST, payload);
  } catch (e) {
    return nativeError(e);
  }
}

function publicJob(j) {
  const { port, ...rest } = j;
  return rest;
}

function broadcast(job) {
  const msg = { type: "job", job: publicJob(job) };
  if (job.tabId != null) browser.tabs.sendMessage(job.tabId, msg).catch(() => {});
  browser.runtime.sendMessage(msg).catch(() => {});   // popup, if open
  updateBadge();
  saveJobs();
}

// Keep the job list across Chromium service-worker restarts.
const jobStore = browser.storage && browser.storage.session;
let jobSaveTimer = null;
function saveJobs() {
  if (!jobStore || jobSaveTimer) return;
  jobSaveTimer = setTimeout(() => {
    jobSaveTimer = null;
    Promise.resolve().then(() => jobStore.set({ jobs: [...jobs.values()].slice(-50).map(publicJob) })).catch(() => {});
  }, 500);
}
const jobsReady = !jobStore ? Promise.resolve() : Promise.resolve().then(() => jobStore.get("jobs")).then(r => {
  for (const j of (r && r.jobs) || []) {
    if (jobs.has(j.id)) continue;
    if (j.state === "running") Object.assign(j, { state: "error", error: "Interrupted (the browser stopped the extension's background worker)." });
    jobs.set(j.id, j);
  }
}).catch(() => {});

function updateBadge() {
  const active = [...jobs.values()].filter(j => j.state === "running").length;
  YTDL.action().setBadgeText({ text: active ? String(active) : "" });
  YTDL.action().setBadgeBackgroundColor({ color: "#e62117" });
}

/** Native "choose folder" dialog in the helper. save=true stores it as the default save folder. */
async function pickFolder(initial, save) {
  const r = await callHost({ cmd: "pickFolder", initial: initial || undefined });
  if (r && !r.ok && /unknown command/i.test(r.error || ""))
    return { ok: false, error: "Your helper is too old for the folder picker. Re-run install.bat / install.sh from version 1.3.0 or newer, then restart the browser." };
  if (r && r.ok && r.path && save) await YTDL.saveSettings({ downloadDir: r.path });
  return r;
}

async function startDownload(req, tabId) {
  const settings = await YTDL.getSettings();
  if (req.downloadDir) settings.downloadDir = req.downloadDir;
  else if (settings.askWhere) {
    const r = await pickFolder(settings.downloadDir, false);
    if (!r || !r.ok) return { ok: false, error: (r && r.error) || "Folder picker failed" };
    if (r.cancelled) return { ok: false, cancelled: true };
    settings.downloadDir = r.path;
  }
  const id = nextId++;
  const job = {
    id, tabId, url: req.url, title: req.title || req.url, label: req.label || req.kind,
    state: "running", stage: "starting", percent: 0, started: Date.now()
  };
  jobs.set(id, job);

  let port;
  try {
    port = browser.runtime.connectNative(HOST);
  } catch (e) {
    Object.assign(job, { state: "error", ...nativeError(e) });
    broadcast(job);
    return publicJob(job);
  }
  job.port = port;

  port.onMessage.addListener(m => {
    if (m.type === "progress") {
      Object.assign(job, {
        stage: m.stage, percent: m.percent != null ? m.percent : job.percent,
        speed: m.speed, eta: m.eta, downloaded: m.downloaded, total: m.total,
        file: m.file || job.file, detail: m.detail
      });
    } else if (m.type === "done") {
      Object.assign(job, { state: "done", stage: "done", percent: 100, path: m.path, dir: m.dir, warnings: m.warnings });
    } else if (m.type === "error") {
      Object.assign(job, { state: "error", error: m.error, hints: m.hints });
    } else if (m.type === "cancelled") {
      job.state = "cancelled";
    }
    broadcast(job);
  });
  port.onDisconnect.addListener(p => {
    if (job.state === "running") {
      if (p.error) Object.assign(job, { state: "error", ...nativeError(p.error) });
      else Object.assign(job, { state: "error", error: "The helper exited unexpectedly. See the extension's console for details (Firefox: Ctrl+Shift+J; Chrome/Edge: extensions page → service worker → Inspect)." });
      broadcast(job);
    }
    delete job.port;
    updateBadge();
  });

  const { type, ...rest } = req;
  port.postMessage({ cmd: "download", ...rest, settings });
  broadcast(job);
  return publicJob(job);
}

function cancelJob(id) {
  const job = jobs.get(id);
  if (!job || !job.port) return false;
  try { job.port.postMessage({ cmd: "cancel" }); } catch (e) {}
  setTimeout(() => { try { job.port && job.port.disconnect(); } catch (e) {} }, 500);
  job.state = "cancelled";
  broadcast(job);
  return true;
}

// sendResponse + `return true` works in both Firefox and Chromium (Chromium ignores returned promises).
browser.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  const r = handle(msg, sender);
  if (!r || typeof r.then !== "function") return false;
  r.then(sendResponse, e => sendResponse({ ok: false, error: String((e && e.message) || e) }));
  return true;
});

function handle(msg, sender) {
  const tabId = sender.tab ? sender.tab.id : msg.tabId;
  switch (msg.type) {
    case "ping":
      return callHost({ cmd: "ping" });
    case "formats": {
      const c = formatCache.get(msg.url);
      if (c && !msg.refresh && Date.now() - c.time < 5 * 60 * 1000) return Promise.resolve(c.data);
      return callHost({ cmd: "formats", url: msg.url }).then(data => {
        if (data && data.ok) formatCache.set(msg.url, { time: Date.now(), data });
        return data;
      });
    }
    case "download":
      return startDownload(msg, tabId);
    case "cancel":
      return Promise.resolve(cancelJob(msg.id));
    case "jobs":
      return jobsReady.then(() => [...jobs.values()].map(publicJob).reverse());
    case "clearJobs":
      return jobsReady.then(() => {
        for (const [id, j] of jobs) if (j.state !== "running") jobs.delete(id);
        updateBadge();
        saveJobs();
        return true;
      });
    case "reveal":
      return callHost({ cmd: "reveal", path: msg.path });
    case "update":
      formatCache.clear();
      return callHost({ cmd: "update" });
    case "media":
      return Sniffer.ready.then(() => Sniffer.list(msg.tabId));
    case "mediaClear":
      return Sniffer.ready.then(() => { Sniffer.clear(msg.tabId); return true; });
    case "pickFolder":
      return pickFolder(msg.initial, !!msg.save);
    case "openOptions":
      return browser.runtime.openOptionsPage().then(() => true);
  }
  return false;
}
