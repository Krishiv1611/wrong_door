// Registers the service worker that runs Wrong Door in this browser, then offers the desk link.
const $ = (id) => document.getElementById(id);
let attempt = 0;
let slowTimer = null;

function setStatus(text, step) {
  $("status").textContent = text;
  if (step !== undefined) { $("progress").value = step; }
}

function showFallback(prominent, note = "") {
  const box = $("fallback-box");
  box.classList.toggle("prominent", Boolean(prominent));
  $("fallback-note").textContent = note;
}

function clearSlowTimer() {
  if (slowTimer !== null) {
    clearTimeout(slowTimer);
    slowTimer = null;
  }
}

async function controlled(timeoutMs = 30000) {
  if (navigator.serviceWorker.controller) { return; }
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      navigator.serviceWorker.removeEventListener("controllerchange", onChange);
      reject(new Error("Service worker did not take control in time."));
    }, timeoutMs);
    function onChange() {
      clearTimeout(timer);
      resolve();
    }
    navigator.serviceWorker.addEventListener("controllerchange", onChange, { once: true });
  });
}

async function ask(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) { throw new Error(await res.text()); }
  return res.json();
}

// ?go=<path inside this demo> opens that page once Python is ready: a scanned QR code or a "Check your
// ticket" link works on a first visit. Only plain relative paths are followed, never another site.
const GO = new URLSearchParams(location.search).get("go");

function safeGo(raw) {
  if (!raw || raw.length > 300) { return null; }
  if (!/^[a-z][a-z0-9_\-./]*(\?[A-Za-z0-9_\-.~%&=+:]*)?$/.test(raw)) { return null; }
  if (raw.includes("..") || raw.includes("//")) { return null; }
  return raw;
}

async function showInstantTicket() {
  const path = safeGo(GO);
  if (!path || !path.startsWith("history/ticket?")) { return; }
  const params = new URL(path, location.href).searchParams;
  const names = ["room", "day", "time", "title", "guid"];
  if ([...params.keys()].some((key) => !names.includes(key) || params.getAll(key).length !== 1)) { return; }
  const query = names.map((name) => params.get(name)?.trim() || null);
  const answers = await ask("instant.json");
  const answer = answers[JSON.stringify(query)];
  if (!answer) { return; }
  if (answer.answer_line) {
    $("instant-answer").textContent = answer.answer_line;
  } else if (answer.choices?.length > 1) {
    $("instant-answer").textContent = "More than one talk matches that ticket.";
    $("instant-choices").replaceChildren(...answer.choices.map((choice) => {
      const item = document.createElement("li");
      item.textContent = choice.title;
      return item;
    }));
    $("instant-choices").hidden = false;
  } else {
    return;
  }
  $("instant-ticket").hidden = false;
}

function showReady(key, message, storageWarning = "") {
  const warn = storageWarning ? ` Note: ${storageWarning}` : "";
  setStatus(message + warn, 4);
  $("open-desk").href = `desk#k=${encodeURIComponent(key)}`;
  $("open-desk").hidden = false;
  $("reset").hidden = false;
  $("retry").hidden = true;
  $("rule-demo").hidden = true;
  $("rule-demo").open = false;
  $("rule-demo").hidden = false;
  $("rule-demo").open = true;
  if (location.hash === "#rule-demo") { $("rule-demo").scrollIntoView({ block: "start" }); }
  $("choice-box").hidden = true;
  $("reset-confirm-box").hidden = true;
  showFallback(false);
  const go = safeGo(GO);
  if (go) {
    setStatus("Ready. Opening the page you asked for…", 4);
    location.replace(go);
  } else if (GO) {
    setStatus(`${message} (The link asked for a page this demo cannot open.)`, 4);
  }
}

async function start() {
  const mine = ++attempt;
  clearSlowTimer();
  $("open-desk").hidden = true;
  $("reset").hidden = true;
  $("retry").hidden = true;
  $("rule-demo").hidden = true;
  $("rule-demo").open = false;
  $("choice-box").hidden = true;
  $("reset-confirm-box").hidden = true;
  showFallback(false);
  if (!("serviceWorker" in navigator) || !navigator.serviceWorker) {
    setStatus("This browser cannot run the live demo (no service workers). Open the recorded run or run it locally.");
    showFallback(true, "Use the recorded run or run python -m wrongdoor on your own computer.");
    return;
  }
  slowTimer = setTimeout(() => {
    if (mine === attempt) {
      showFallback(true, "Still starting in this browser. You can keep waiting or open the recorded run now.");
    }
  }, 12000);
  const params = new URLSearchParams(location.search);
  setStatus("Installing the in-browser server…", 1);
  await navigator.serviceWorker.register("sw.js", { type: "module", scope: "./" });
  await navigator.serviceWorker.ready;
  await controlled();
  if (mine !== attempt) { return; }
  setStatus("Loading Python and Wrong Door…", 2);
  let target = "__live/key";
  const wantMoment = params.has("moment") ? params.get("moment") : null;
  if (params.has("reset")) {
    target = "__live/reset";
  } else if (wantMoment !== null) {
    target = `__live/moment?name=${encodeURIComponent(wantMoment)}`;
  }
  setStatus("Restoring the exercise…", 3);
  const info = await ask(target);
  if (mine !== attempt) { return; }
  clearSlowTimer();
  if (params.has("reset")) {
    sessionStorage.removeItem("wd-event");
    history.replaceState(null, "", "./");
  }
  if (info.needsChoice) {
    setStatus(`You already have an exercise saved in this browser. Keep it, or replace it with "${info.moment}"?`, 3);
    $("choice-box").hidden = false;
    $("continue-work").onclick = () => {
      history.replaceState(null, "", "./");
      showReady(info.key, "Ready. Your current exercise is still available.", info.storageWarning);
    };
    $("replace-work").onclick = async () => {
      const replaceAttempt = ++attempt;
      $("choice-box").hidden = true;
      setStatus(`Replacing with "${info.moment}"…`, 3);
      try {
        const next = await ask(`__live/moment?name=${encodeURIComponent(info.moment)}&replace=1`);
        if (replaceAttempt !== attempt) { return; }
        sessionStorage.removeItem("wd-event");
        history.replaceState(null, "", "./");
        showReady(next.key, `Ready. Opened the "${next.moment}" moment of the FOSDEM 2025 sandbox.`,
                  next.storageWarning);
        showMomentHint(next.moment);
      } catch (err) {
        if (replaceAttempt !== attempt) { return; }
        showReady(info.key, `Could not replace your exercise (${err.message}). Previous exercise kept.`);
        showFallback(true);
      }
    };
    return;
  }
  if (wantMoment !== null && !info.unknown) {
    sessionStorage.removeItem("wd-event");
    history.replaceState(null, "", "./");
  } else if (info.unknown) {
    history.replaceState(null, "", "./");
  }
  if (info.unknown) {
    const tail = info.hadSaved
      ? "Your current exercise is still available."
      : "Started a fresh FOSDEM 2025 sandbox.";
    showReady(info.key, `Ready. Unknown moment "${info.unknown}". ${tail}`, info.storageWarning);
  } else if (info.moment) {
    showReady(info.key, `Ready. Opened the "${info.moment}" moment of the FOSDEM 2025 sandbox.`,
              info.storageWarning);
    showMomentHint(info.moment);
  } else {
    showReady(info.key, "Ready. The FOSDEM 2025 sandbox is open in this browser.", info.storageWarning);
    showMomentHint("");
  }
}

function showMomentHint(moment) {
  const hint = $("moment-hint");
  if (!hint) { return; }
  if (moment === "old-sheet-up") {
    hint.textContent = "Next: open the desk, resume UD2.218A, compare the naive status board, then report sheet S-UD2.218A-2-01 removed to reach All doors done.";
    hint.hidden = false;
  } else {
    hint.textContent = "";
    hint.hidden = true;
  }
}

function runStart() {
  const mine = attempt + 1;
  start().catch((err) => {
    if (mine !== attempt) { return; }
    clearSlowTimer();
    setStatus(`The live demo could not start: ${err.message}`);
    $("retry").hidden = false;
    showFallback(true, "You can retry or open the recorded run instead.");
  });
}

$("retry").addEventListener("click", runStart);

$("reset").addEventListener("click", () => {
  $("reset-confirm-box").hidden = false;
});

$("cancel-reset").addEventListener("click", () => {
  $("reset-confirm-box").hidden = true;
});

$("confirm-reset").addEventListener("click", async () => {
  const mine = ++attempt;
  $("open-desk").hidden = true;
  $("reset-confirm-box").hidden = true;
  setStatus("Resetting to a fresh sandbox…", 3);
  try {
    const { key, storageWarning } = await ask("__live/reset");
    if (mine !== attempt) { return; }
    sessionStorage.removeItem("wd-event");
    showReady(key, "Reset. A fresh FOSDEM 2025 sandbox is open in this browser.", storageWarning);
  } catch (err) {
    if (mine !== attempt) { return; }
    setStatus(`Reset failed: ${err.message}`);
    $("retry").hidden = false;
    showFallback(true);
  }
});

const ruleButtons = [...$("rule-demo").querySelectorAll("button")];
for (const button of ruleButtons) {
  button.addEventListener("click", async () => {
    for (const choice of ruleButtons) { choice.disabled = true; }
    $("rule-result").textContent = "Comparing the two results…";
    try {
      const { normal, broken, caught_by: guard } = await ask(`__live/compare-rule?rule=${button.dataset.rule}`);
      $("rule-result").textContent = `Normal rule: ${normal}. Broken rule: ${broken}. Check: ${guard}.`;
    } catch {
      $("rule-result").textContent = "The comparison could not run. Try again.";
    } finally {
      for (const choice of ruleButtons) { choice.disabled = false; }
    }
  });
}

showInstantTicket().catch(() => {}); // The live route remains available if the preview is missing.
runStart();
