// Door sign client (walking skeleton): poll the card, render it with textContent, report it.
const params = new URLSearchParams(location.hash.slice(1) || location.search.slice(1));
const ev = params.get("event"), door = params.get("door");
const binding = params.get("binding"), token = params.get("token");
const POLL_MS = 2000;

function render(card) {
  document.getElementById("door").textContent = card.door_label;
  const list = document.getElementById("here");
  list.replaceChildren(...card.here.map((s) => {
    const li = document.createElement("li");
    li.textContent = `${s.start.slice(11, 16)} ${s.title}`;
    return li;
  }));
}

async function poll() {
  try {
    const q = new URLSearchParams({ binding, token });
    const res = await fetch(`/api/doors/${encodeURIComponent(ev)}/${encodeURIComponent(door)}/card?${q}`);
    if (!res.ok) throw new Error(`card ${res.status}`);
    const body = await res.json();
    render(body.card);
    await fetch(`/api/doors/${encodeURIComponent(ev)}/${encodeURIComponent(door)}/receipt`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Door-Token": token },
      body: JSON.stringify({ binding, epoch: body.epoch, serve_seq: body.serve_seq,
                             door_rev: body.door_rev, fingerprint: body.fingerprint }),
    });
    document.getElementById("status").textContent = "";
  } catch (err) {
    document.getElementById("status").textContent = "Not connected to the desk.";
  }
}

poll();
setInterval(poll, POLL_MS);
