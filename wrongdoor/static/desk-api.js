// Operator API, browser session key, and opening desk links.
import { appUrl } from "./base.js";
import { requestKey } from "./request-key.js";

const hash = new URLSearchParams(location.hash.slice(1));
if (hash.get("k")) { sessionStorage.setItem("wd-key", hash.get("k")); }
if (hash.get("event")) { sessionStorage.setItem("wd-event", hash.get("event")); }
if (location.hash) { history.replaceState(null, "", location.pathname); }
const KEY = sessionStorage.getItem("wd-key") || "";
const $ = (id) => document.getElementById(id);
const hhmm = (iso) => iso.slice(11, 16);
const newKey = () => requestKey();

async function api(method, path, body, signal) {
  let res;
  try {
    res = await fetch(appUrl(path), {
      method, cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-Operator-Key": KEY },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (err) {
    if (err && err.name === "AbortError") { return { status: -1, data: {}, aborted: true }; }
    return { status: 0, data: { error: "Not confirmed · check the connection and retry." } };
  }
  const raw = await res.text();
  if (!raw) { return { status: res.status, data: {} }; }
  try {
    return { status: res.status, data: JSON.parse(raw) };
  } catch (err) {
    return { status: res.status, data: { error: `Unexpected response from server (${res.status}).` } };
  }
}

function showLink(url, text) {
  $("preview").hidden = false;
  const a = document.createElement("a");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = text;
  const p = document.createElement("p");
  p.append("The browser blocked the new window. Open it here: ", a);
  $("links").replaceChildren(p);
}

function openOrLink(url, label) {
  const win = window.open(url, "_blank");
  if (!win) {
    showLink(url, label);
    return false;
  }
  return true;
}

export { $, KEY, api, hhmm, newKey, openOrLink };
