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
