// Registers the service worker that runs Wrong Door in this browser, then offers the desk link.
const $ = (id) => document.getElementById(id);
const say = (text, step) => { $("status").textContent = text; if (step !== undefined) { $("progress").value = step; } };

async function controlled() {
  if (navigator.serviceWorker.controller) { return; }
  await new Promise((resolve) => navigator.serviceWorker.addEventListener("controllerchange", resolve, { once: true }));
}

async function ask(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) { throw new Error(await res.text()); }
  return res.json();
}

async function start() {
  if (!("serviceWorker" in navigator)) {
    say("This browser cannot run the live demo (no service workers). Try a recent Chrome, Firefox or Safari.");
    return;
  }
  const params = new URLSearchParams(location.search);
  say("Installing the in-browser server…", 1);
  await navigator.serviceWorker.register("sw.js", { type: "module", scope: "./" });
  await navigator.serviceWorker.ready;
  await controlled();
  say("Loading Python and Wrong Door (first visit: about 7 MB)…", 2);
  let target = "__live/key";
  if (params.has("reset")) {
    target = "__live/reset";
  } else if (params.has("moment")) {
    target = `__live/moment?name=${encodeURIComponent(params.get("moment"))}`;
  }
  const info = await ask(target);
  if (params.has("reset") || params.has("moment")) {
    sessionStorage.removeItem("wd-event");
    history.replaceState(null, "", "./");
  }
  if (info.unknown) {
    say(`Ready. Unknown moment "${info.unknown}" — opened a fresh FOSDEM 2025 sandbox instead.`, 4);
  } else if (info.moment) {
    say(`Ready. Opened the "${info.moment}" moment of the FOSDEM 2025 sandbox.`, 4);
  } else {
    say("Ready. The FOSDEM 2025 sandbox is open in this browser.", 4);
  }
  $("open-desk").href = `desk#k=${encodeURIComponent(info.key)}`;
  $("open-desk").hidden = false;
  $("reset").hidden = false;
}

$("reset").addEventListener("click", async () => {
  $("open-desk").hidden = true;
  say("Resetting to a fresh sandbox…", 2);
  try {
    const { key } = await ask("__live/reset");
    $("open-desk").href = `desk#k=${encodeURIComponent(key)}`;
    $("open-desk").hidden = false;
    say("Reset. A fresh FOSDEM 2025 sandbox is open in this browser.", 4);
  } catch (err) {
    say(`Reset failed: ${err.message}`);
  }
});

start().catch((err) => say(`The live demo could not start: ${err.message}`));
