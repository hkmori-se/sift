/* Runs before the panel draws: apply the last theme to avoid a flash. */
try {
  const t = localStorage.getItem("sift-theme");
  const dark = t === "dark" || (t !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const a = localStorage.getItem("sift-accent");
  if (a) document.documentElement.style.setProperty("--amber", a);
  const f = JSON.parse(localStorage.getItem("sift-font") || "null");
  if (f && f.stack) { document.documentElement.style.setProperty("--sans", f.stack); document.documentElement.style.setProperty("--serif", f.stack); }
  if (f && f.fs) document.documentElement.style.setProperty("--fs", String(f.fs));
} catch (e) { /* storage may be unavailable */ }
