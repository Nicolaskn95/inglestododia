"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { clearAllSessionBootstrapCache } from "@/features/daily-session/session-storage";
import {
  ApiClientError,
  createApiClient,
  skipCefrOnboarding as skipCefrOnboardingRequest,
  type ApiClientPort,
} from "@/shared/api/client";
import type {
  CognitiveProfile,
  SkipCefrOnboardingRequest,
  UserSessionDTO,
} from "@/shared/api/contracts";
import {
  clearStoredAuthToken,
  readStoredAuthToken,
  saveStoredAuthToken,
  subscribeUnauthorized,
} from "./token-storage";

export type AuthStatus = "loading" | "unauthenticated" | "authenticated";

export interface AuthContextValue {
  readonly status: AuthStatus;
  readonly user: UserSessionDTO | null;
  login(username: string, password: string): Promise<UserSessionDTO>;
  logout(): Promise<void>;
  refreshMe(): Promise<UserSessionDTO | null>;
  updatePreferences(profile: CognitiveProfile): Promise<UserSessionDTO>;
  skipOnboarding?(req?: SkipCefrOnboardingRequest): Promise<UserSessionDTO>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export interface AuthProviderProps {
  readonly children: ReactNode;
  readonly apiClient?: ApiClientPort;
}

export function AuthProvider({ children, apiClient }: AuthProviderProps) {
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<UserSessionDTO | null>(null);

  useEffect(() => {
    const unsubscribe = subscribeUnauthorized(() => {
      clearAllSessionBootstrapCache();
      setUser(null);
      setStatus("unauthenticated");
    });

    const token = readStoredAuthToken();
    if (!token) {
      setUser(null);
      setStatus("unauthenticated");
      return unsubscribe;
    }

    const controller = new AbortController();
    let active = true;

    const verifySession = async () => {
      try {
        const me = await client.fetchMe({ signal: controller.signal });
        if (!active) {
          return;
        }
        setUser(me);
        setStatus("authenticated");
      } catch (error: unknown) {
        if (!active) {
          return;
        }
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        clearStoredAuthToken();
        clearAllSessionBootstrapCache();
        setUser(null);
        setStatus("unauthenticated");
      }
    };

    void verifySession();

    return () => {
      active = false;
      controller.abort();
      unsubscribe();
    };
  }, [client]);

  const login = useCallback(
    async (username: string, password: string): Promise<UserSessionDTO> => {
      const tokenResponse = await client.login({ username, password });
      clearAllSessionBootstrapCache();
      saveStoredAuthToken(tokenResponse.access_token);
      setUser(tokenResponse.user);
      setStatus("authenticated");
      return tokenResponse.user;
    },
    [client],
  );

  const logout = useCallback(async (): Promise<void> => {
    try {
      await client.logout();
    } catch {
      // Clear local session state even if server logout fails or token already expired.
    } finally {
      clearStoredAuthToken();
      clearAllSessionBootstrapCache();
      setUser(null);
      setStatus("unauthenticated");
    }
  }, [client]);

  const refreshMe = useCallback(async (): Promise<UserSessionDTO | null> => {
    try {
      const me = await client.fetchMe();
      setUser(me);
      setStatus("authenticated");
      return me;
    } catch (error: unknown) {
      if (error instanceof ApiClientError && error.kind === "unauthorized") {
        clearStoredAuthToken();
        clearAllSessionBootstrapCache();
        setUser(null);
        setStatus("unauthenticated");
        return null;
      }
      throw error;
    }
  }, [client]);

  const updatePreferences = useCallback(
    async (profile: CognitiveProfile): Promise<UserSessionDTO> => {
      const updated = await client.updatePreferences({
        cognitive_profile: profile,
      });
      if (updated) {
        setUser(updated);
        setStatus("authenticated");
        return updated;
      }
      let nextSnapshot: UserSessionDTO | null = null;
      setUser((prev) => {
        if (!prev) {
          return prev;
        }
        nextSnapshot = { ...prev, cognitive_profile: profile };
        return nextSnapshot;
      });
      return (
        nextSnapshot ?? {
          user_id: "",
          username: "",
          display_name: "",
          onboarding_completed: false,
          cefr_band: null,
          timezone: "America/Sao_Paulo",
          cefr_profile: null,
          cognitive_profile: profile,
        }
      );
    },
    [client],
  );

  const skipOnboarding = useCallback(
    async (req?: SkipCefrOnboardingRequest): Promise<UserSessionDTO> => {
      const updated = client.skipCefrOnboarding
        ? await client.skipCefrOnboarding(req)
        : await skipCefrOnboardingRequest(req);
      setUser(updated);
      setStatus("authenticated");
      return updated;
    },
    [client],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      login,
      logout,
      refreshMe,
      updatePreferences,
      skipOnboarding,
    }),
    [login, logout, refreshMe, skipOnboarding, status, updatePreferences, user],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth deve ser utilizado dentro de <AuthProvider>.");
  }
  return ctx;
}
