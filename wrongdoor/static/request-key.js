// Shared request-key helpers. Uses crypto.getRandomValues so plain HTTP LAN pages work too.
export function requestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (n) => n.toString(16).padStart(2, "0")).join("");
}

export function intentKey(store, intent) {
  let key = store.get(intent);
  if (!key) {
    key = requestKey();
    store.set(intent, key);
  }
  return key;
}
