// Identity data cached on the phone (names, parents, village, growth) is encrypted with AES-GCM.
// The key is derived (HKDF-SHA-256) from the session token, so a new login or logout makes old
// ciphertext unreadable and the cache is simply refetched.

const enc = new TextEncoder();
const dec = new TextDecoder();
let cached: { token: string; key: CryptoKey } | null = null;

export async function sessionKey(token: string): Promise<CryptoKey> {
  if (cached?.token === token) return cached.key;
  const base = await crypto.subtle.importKey("raw", enc.encode(token), "HKDF", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: enc.encode("poshan-sajag/offline/v1"), info: enc.encode("identity-cache") },
    base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"],
  );
  cached = { token, key };
  return key;
}

export interface Sealed { iv: Uint8Array; data: ArrayBuffer }

export async function seal(key: CryptoKey, value: unknown): Promise<Sealed> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv as BufferSource }, key, enc.encode(JSON.stringify(value)));
  return { iv, data };
}

/** Returns null when the ciphertext belongs to another session (or was tampered with). */
export async function open<T>(key: CryptoKey, s: Sealed): Promise<T | null> {
  try {
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: s.iv as BufferSource }, key, s.data);
    return JSON.parse(dec.decode(plain)) as T;
  } catch {
    return null;
  }
}
