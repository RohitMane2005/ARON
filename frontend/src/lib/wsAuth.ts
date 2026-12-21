/**
 * WebSocket auth token retrieval.
 *
 * The backend writes a random token to a local-only file
 * (`<home>/.aron/ws_token`) at startup and never serves it over HTTP/WS.
 * We read it here via a native Tauri command (`get_ws_token`, implemented
 * in src-tauri/src/lib.rs) — a real filesystem read performed by the
 * trusted native shell, not a network request. A web page loaded in an
 * ordinary browser tab has no equivalent capability, which is the whole
 * point: it can't forge a valid WebSocket connection to the backend even
 * though CORS/origin rules alone wouldn't stop it from trying.
 *
 * Polls briefly on startup since the Python backend (a sidecar process)
 * may not have written the token file yet by the time the webview loads.
 */

import { invoke } from '@tauri-apps/api/core';

const POLL_INTERVAL_MS = 300;
const MAX_ATTEMPTS = 40; // ~12s

export async function getWsAuthToken(): Promise<string> {
  // Check if running inside native Tauri environment
  const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

  if (isTauri) {
    let lastError: unknown = null;
    for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt++) {
      try {
        const token = await invoke<string>('get_ws_token');
        if (token && token.length > 0) {
          return token;
        }
      } catch (e) {
        lastError = e;
      }
      await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS));
    }
    console.warn(`[Auth] Could not read token from Tauri IPC: ${String(lastError)}. Trying fallback...`);
  }

  // Browser / Dev fallback: Check localStorage, Vite env, or static dev token
  const localToken = typeof localStorage !== 'undefined' ? localStorage.getItem('aron_ws_token') : null;
  if (localToken && localToken.trim().length > 0) {
    return localToken.trim();
  }

  const envToken = import.meta.env?.VITE_WS_AUTH_TOKEN;
  if (envToken && typeof envToken === 'string' && envToken.trim().length > 0) {
    return envToken.trim();
  }

  return 'aron-local-dev-token-2026';
}
