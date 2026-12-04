import type { SessionBootstrapResponse } from "@/shared/api/contracts";

const STORAGE_PREFIX = "ecs:session:";

export function saveSessionBootstrapCache(session: SessionBootstrapResponse): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.sessionStorage.setItem(
      `${STORAGE_PREFIX}${session.session_id}`,
      JSON.stringify(session),
    );
  } catch {
    // Ignore storage quota or privacy-mode exceptions cleanly.
  }
}

export function readSessionBootstrapCache(
  sessionId: string,
): SessionBootstrapResponse | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.sessionStorage.getItem(`${STORAGE_PREFIX}${sessionId}`);
    if (!raw) {
      return null;
    }
    return JSON.parse(raw) as SessionBootstrapResponse;
  } catch {
    return null;
  }
}

export function clearSessionBootstrapCache(sessionId: string): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.sessionStorage.removeItem(`${STORAGE_PREFIX}${sessionId}`);
  } catch {
    // Ignore storage exceptions.
  }
}

export function clearAllSessionBootstrapCache(): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    const keysToRemove: string[] = [];
    for (let index = 0; index < window.sessionStorage.length; index += 1) {
      const key = window.sessionStorage.key(index);
      if (key !== null && key.startsWith(STORAGE_PREFIX)) {
        keysToRemove.push(key);
      }
    }
    for (const key of keysToRemove) {
      window.sessionStorage.removeItem(key);
    }
  } catch {
    // Ignore storage exceptions.
  }
}
