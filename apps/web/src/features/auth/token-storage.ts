const AUTH_TOKEN_STORAGE_KEY = "ecs:auth:access_token";

type UnauthorizedListener = () => void;

const unauthorizedListeners = new Set<UnauthorizedListener>();

export function readStoredAuthToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
    if (!raw || raw.trim().length === 0) {
      return null;
    }
    return raw;
  } catch {
    return null;
  }
}

export function saveStoredAuthToken(token: string): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage quota or privacy-mode exceptions cleanly.
  }
}

export function clearStoredAuthToken(): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage exceptions cleanly.
  }
}

export function subscribeUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

export function notifyUnauthorized(): void {
  clearStoredAuthToken();
  for (const listener of unauthorizedListeners) {
    try {
      listener();
    } catch {
      // Keep remaining unauthorized subscribers isolated.
    }
  }
}
