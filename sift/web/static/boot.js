/* Runs before the panel draws: apply the last theme to avoid a flash. */
try {
  const t = localStorage.getItem("sift-theme");
  const dark = t === "dark" || (t !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const a = localStorage.getItem("sift-accent");
  if (a) document.documentElement.style.setProperty("--amber", a);
} catch (e) { /* storage may be unavailable */ }
