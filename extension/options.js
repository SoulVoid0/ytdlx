const KEYS = Object.keys(YTDL.DEFAULTS);

async function load() {
  const s = await YTDL.getSettings();
  for (const k of KEYS) {
    const e = document.getElementById(k);
    if (!e) continue;
    if (e.type === "checkbox") e.checked = !!s[k]; else e.value = s[k] ?? "";
  }
}

document.getElementById("save").onclick = async () => {
  const patch = {};
  for (const k of KEYS) {
    const e = document.getElementById(k);
    if (!e) continue;
    patch[k] = e.type === "checkbox" ? e.checked : e.value.trim();
  }
  if (!patch.filenameTemplate) patch.filenameTemplate = YTDL.DEFAULTS.filenameTemplate;
  await YTDL.saveSettings(patch);
  const s = document.getElementById("saved");
  s.textContent = "Saved ✓";
  setTimeout(() => (s.textContent = ""), 2000);
};

load();
