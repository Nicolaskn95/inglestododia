import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AuthContext,
  AuthProvider,
  type AuthContextValue,
} from "@/features/auth/AuthContext";
import { LoginView } from "@/features/auth/LoginView";
import { RouteGuard } from "@/features/auth/RouteGuard";
import {
  readStoredAuthToken,
  saveStoredAuthToken,
} from "@/features/auth/token-storage";
import { QuickSetupView } from "@/features/daily-session/QuickSetupView";
import {
  clearAllSessionBootstrapCache,
  readSessionBootstrapCache,
  saveSessionBootstrapCache,
} from "@/features/daily-session/session-storage";
import { CefrOnboardingView } from "@/features/onboarding/CefrOnboardingView";
import { TelemetryDashboard } from "@/features/telemetry/TelemetryDashboard";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import type {
  AuthTokenResponse,
  CefrOnboardingResponse,
  HomeDashboardResponse,
  SessionBootstrapResponse,
  TelemetryOverviewResponse,
  UserSessionDTO,
} from "@/shared/api/contracts";

const mockPush = vi.fn();
const mockReplace = vi.fn();
const mockRouter = {
  push: mockPush,
  replace: mockReplace,
};
let mockPathname = "/";

vi.mock("next/navigation", () => ({
  useRouter: () => mockRouter,
  usePathname: () => mockPathname,
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockPush.mockReset();
  mockReplace.mockReset();
  mockPathname = "/";
  window.localStorage.clear();
  window.sessionStorage.clear();
});

const USER_ONBOARDED: UserSessionDTO = {
  user_id: "00000000-0000-4000-8000-000000000010",
  username: "ana.silva",
  display_name: "Ana Silva",
  onboarding_completed: true,
  cefr_band: "A1",
  timezone: "America/Sao_Paulo",
  cefr_profile: null,
};

const USER_PENDING_ONBOARDING: UserSessionDTO = {
  ...USER_ONBOARDED,
  onboarding_completed: false,
  cefr_band: null,
};

const SAMPLE_ONBOARDING_RESULT: CefrOnboardingResponse = {
  assessment_id: "00000000-0000-4000-8000-000000000501",
  user_id: USER_ONBOARDED.user_id,
  input_modality: "text",
  assessed_at: "2026-12-03T12:00:00Z",
  onboarding_completed: true,
  persisted_error_nodes_count: 2,
  assessment: {
    cefr_level: "B1",
    numeric_score: 54,
    confidence_score: 0.82,
    word_count: 55,
    criteria_breakdown: {
      lexical_range: {
        level: "B1",
        score: 58,
        evidence: "Usa vocabulário profissional cotidiano com boa clareza.",
      },
      grammatical_accuracy: {
        level: "A2",
        score: 48,
        evidence: "Oscila em preposições temporais e concordância simples.",
      },
      syntactic_complexity: {
        level: "B1",
        score: 55,
        evidence: "Combina orações com 'because' e 'when'.",
      },
      coherence_and_cohesion: {
        level: "B1",
        score: 56,
        evidence: "Fluxo lógico claro entre rotina e metas de 6 meses.",
      },
    },
    gating_caps_triggered: [
      "Preposição temporal inconsistente limitou avanço para B2.",
    ],
    detected_errors: [
      {
        original_span: "I work in a bank since two years",
        correction: "I have worked at a bank for two years",
        category: "verb_tense",
        explanation_pt:
          "Ações que começaram no passado e continuam no presente exigem Present Perfect com 'for'.",
      },
    ],
    next_focus_pt:
      "Consolidar Present Perfect + 'for/since' e uso de preposições de lugar.",
  },
};

function createMockApiClient(overrides?: Partial<ApiClientPort>): ApiClientPort {
  return {
    login: vi.fn(),
    logout: vi.fn().mockResolvedValue({ logged_out: true }),
    fetchMe: vi.fn(),
    updatePreferences: vi.fn().mockResolvedValue(USER_ONBOARDED),
    submitCefrOnboarding: vi.fn(),
    fetchLatestCefrAssessment: vi.fn(),
    skipCefrOnboarding: vi.fn().mockResolvedValue(USER_ONBOARDED),
    fetchHomeDashboard: vi.fn(),
    createSession: vi.fn(),
    fetchSession: vi.fn(),
    submitWarmupItem: vi.fn(),
    submitProductionTextTurn: vi.fn(),
    submitProductionAudioTurn: vi.fn(),
    synthesizeTts: vi.fn(),
    confirmNoticingSpan: vi.fn(),
    activateSessionNoticing: vi.fn(),
    submitFeedbackAttempt: vi.fn(),
    submitFeedbackAudioAttempt: vi.fn(),
    requestExplicitReveal: vi.fn(),
    finishRehearsal: vi.fn(),
    fetchLearnerProfile: vi.fn(),
    updateMotivations: vi.fn(),
    skipMotivations: vi.fn(),
    setPersonalGoal: vi.fn(),
    answerGoalCheck: vi.fn(),
    answerLevelProposal: vi.fn(),
    setLearnerLevel: vi.fn(),
    updateLearnerPreferences: vi.fn(),
    answerSpeechNudge: vi.fn(),
    completeSession: vi.fn(),
    fetchSessionSummary: vi.fn(),
    fetchTelemetryOverview: vi.fn(),
    ...overrides,
  };
}

describe("LoginView", () => {
  it("submits credentials, saves token/session, and navigates to /onboarding when onboarding is pending", async () => {
    const authResponse: AuthTokenResponse = {
      access_token: "jwt-token-123",
      token_type: "bearer",
      expires_in_seconds: 3600,
      user: USER_PENDING_ONBOARDING,
    };
    const loginFn = vi.fn().mockResolvedValue(authResponse);
    const apiClient = createMockApiClient({ login: loginFn });

    render(
      <AuthProvider apiClient={apiClient}>
        <LoginView apiClient={apiClient} />
      </AuthProvider>,
    );

    // Ensure there is NO public signup/register link
    expect(
      screen.queryByRole("link", { name: /cadastr|registrar|criar conta/i }),
    ).not.toBeInTheDocument();

    fireEvent.change(screen.getByTestId("login-username-input"), {
      target: { value: "ana.silva" },
    });
    fireEvent.change(screen.getByTestId("login-password-input"), {
      target: { value: "secret-pass" },
    });
    fireEvent.click(screen.getByTestId("login-submit-button"));

    await waitFor(() => {
      expect(loginFn).toHaveBeenCalledWith({
        username: "ana.silva",
        password: "secret-pass",
      });
    });

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/onboarding");
    });
    expect(readStoredAuthToken()).toBe("jwt-token-123");
  });

  it("displays readable Portuguese feedback when backend returns HTTP 401", async () => {
    const loginFn = vi.fn().mockRejectedValue(
      new ApiClientError({
        status: 401,
        kind: "unauthorized",
        message: "Invalid credentials",
      }),
    );
    const apiClient = createMockApiClient({ login: loginFn });

    render(<LoginView apiClient={apiClient} />);

    fireEvent.change(screen.getByTestId("login-username-input"), {
      target: { value: "ana.silva" },
    });
    fireEvent.change(screen.getByTestId("login-password-input"), {
      target: { value: "wrong-pass" },
    });
    fireEvent.click(screen.getByTestId("login-submit-button"));

    const errorBanner = await screen.findByTestId("login-error-banner");
    expect(errorBanner).toHaveTextContent(/usuário ou senha inválidos/i);
    expect(mockReplace).not.toHaveBeenCalled();
  });
});

describe("RouteGuard", () => {
  function renderWithAuth(authValue: AuthContextValue, pathname: string) {
    mockPathname = pathname;
    return render(
      <AuthContext.Provider value={authValue}>
        <RouteGuard>
          <div data-testid="protected-content">Conteúdo Protegido</div>
        </RouteGuard>
      </AuthContext.Provider>,
    );
  }

  it("shows loading screen without leaking protected content while status is loading", () => {
    renderWithAuth(
      {
        status: "loading",
        user: null,
        login: vi.fn(),
        logout: vi.fn(),
        refreshMe: vi.fn(),
        updatePreferences: vi.fn(),
      },
      "/",
    );

    expect(screen.getByTestId("auth-loading-screen")).toBeInTheDocument();
    expect(screen.queryByTestId("protected-content")).not.toBeInTheDocument();
    expect(mockReplace).not.toHaveBeenCalled();
  });

  it("redirects unauthenticated users from / to /login and blocks protected content", async () => {
    renderWithAuth(
      {
        status: "unauthenticated",
        user: null,
        login: vi.fn(),
        logout: vi.fn(),
        refreshMe: vi.fn(),
        updatePreferences: vi.fn(),
      },
      "/",
    );

    expect(screen.queryByTestId("protected-content")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/login");
    });
  });

  it("allows unauthenticated users on /login", () => {
    renderWithAuth(
      {
        status: "unauthenticated",
        user: null,
        login: vi.fn(),
        logout: vi.fn(),
        refreshMe: vi.fn(),
        updatePreferences: vi.fn(),
      },
      "/login",
    );

    expect(screen.getByTestId("protected-content")).toBeInTheDocument();
    expect(mockReplace).not.toHaveBeenCalled();
  });

  it("blocks authenticated user with onboarding_completed=false from / and redirects to /onboarding", async () => {
    renderWithAuth(
      {
        status: "authenticated",
        user: USER_PENDING_ONBOARDING,
        login: vi.fn(),
        logout: vi.fn(),
        refreshMe: vi.fn(),
        updatePreferences: vi.fn(),
      },
      "/",
    );

    expect(screen.queryByTestId("protected-content")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/onboarding");
    });
  });

  it("allows authenticated user with onboarding_completed=true on / and redirects /onboarding to /", async () => {
    const authValue: AuthContextValue = {
      status: "authenticated",
      user: USER_ONBOARDED,
      login: vi.fn(),
      logout: vi.fn(),
      refreshMe: vi.fn(),
      updatePreferences: vi.fn(),
    };

    const { unmount } = renderWithAuth(authValue, "/");
    expect(screen.getByTestId("protected-content")).toBeInTheDocument();
    expect(mockReplace).not.toHaveBeenCalled();

    unmount();
    renderWithAuth(authValue, "/onboarding");
    expect(screen.queryByTestId("protected-content")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/");
    });
  });
});

describe("CefrOnboardingView & CefrResultCard", () => {
  it("tracks live word count tiers, enforces spellcheck=false, shows loading, displays CEFR summary, and enters dashboard via refreshMe()", async () => {
    let resolveSubmit: ((val: CefrOnboardingResponse) => void) | undefined;
    const submitCefrOnboarding = vi.fn(
      () =>
        new Promise<CefrOnboardingResponse>((resolve) => {
          resolveSubmit = resolve;
        }),
    );
    const refreshMe = vi.fn().mockResolvedValue({
      ...USER_ONBOARDED,
      cefr_band: "B1",
    });

    const apiClient = createMockApiClient({ submitCefrOnboarding });
    const authValue: AuthContextValue = {
      status: "authenticated",
      user: USER_PENDING_ONBOARDING,
      login: vi.fn(),
      logout: vi.fn(),
      refreshMe,
      updatePreferences: vi.fn().mockResolvedValue(USER_ONBOARDED),
    };

    render(
      <AuthContext.Provider value={authValue}>
        <CefrOnboardingView apiClient={apiClient} />
      </AuthContext.Provider>,
    );

    const textarea = screen.getByTestId("onboarding-response-textarea");
    expect(textarea).toHaveAttribute("spellcheck", "false");
    expect(textarea).toHaveAttribute("autocorrect", "off");
    expect(textarea).toHaveAttribute("autocapitalize", "off");
    expect(textarea).toHaveAttribute("autocomplete", "off");

    const submitButton = screen.getByTestId("onboarding-submit-button");
    expect(submitButton).toBeDisabled();

    // < 20 words -> amber confidence warning, yet allows submission from >= 5 words
    fireEvent.change(textarea, {
      target: { value: "I am Ana and I work as a software developer." },
    });
    expect(screen.getByTestId("onboarding-word-count")).toHaveTextContent("10 palavras");
    expect(screen.getByTestId("onboarding-confidence-indicator")).toHaveTextContent(
      /40–50\+ palavras/i,
    );
    expect(submitButton).toBeEnabled();

    // 20-49 words -> cobalt progress
    const thirtyWords = Array.from({ length: 30 }, (_, idx) => `word${idx}`).join(" ");
    fireEvent.change(textarea, { target: { value: thirtyWords } });
    expect(screen.getByTestId("onboarding-word-count")).toHaveTextContent("30 palavras");
    expect(screen.getByTestId("onboarding-confidence-indicator")).toHaveTextContent(
      /50\+ palavras garantem alta confiança/i,
    );

    // >= 50 words -> emerald ideal sample
    const fiftyFiveWords =
      "Hello, my name is Ana and I work in a bank since two years. Every morning I wake up early, review engineering priorities, join standup meetings with my team, and solve backend problems. In the next six months I want to speak English with more precision so I can lead international technical interviews confidently.";
    fireEvent.change(textarea, { target: { value: fiftyFiveWords } });
    expect(screen.getByTestId("onboarding-confidence-indicator")).toHaveTextContent(
      /amostra ideal para diagnóstico preciso/i,
    );

    fireEvent.click(submitButton);

    expect(await screen.findByTestId("onboarding-loading-banner")).toBeInTheDocument();
    expect(submitCefrOnboarding).toHaveBeenCalledWith({
      input_modality: "text",
      task_prompt: expect.stringContaining("next six months"),
      user_response: fiftyFiveWords,
    });

    // Resolve assessment -> MUST show CefrResultCard BEFORE calling refreshMe()
    resolveSubmit?.(SAMPLE_ONBOARDING_RESULT);

    const resultCard = await screen.findByTestId("cefr-result-card");
    expect(resultCard).toBeInTheDocument();
    expect(refreshMe).not.toHaveBeenCalled();

    expect(screen.getByTestId("cefr-detected-level")).toHaveTextContent("CEFR B1");
    expect(screen.getByTestId("cefr-numeric-score")).toHaveTextContent("54/100");
    expect(screen.getByTestId("cefr-confidence-score")).toHaveTextContent("82%");
    expect(screen.getByTestId("cefr-next-focus")).toHaveTextContent(
      SAMPLE_ONBOARDING_RESULT.assessment.next_focus_pt,
    );
    expect(screen.getByTestId("cefr-gating-caps")).toHaveTextContent(
      "Preposição temporal inconsistente",
    );
    expect(screen.getByTestId("cefr-detected-errors")).toHaveTextContent(
      "I work in a bank since two years",
    );
    expect(screen.getByTestId("cefr-detected-errors")).toHaveTextContent(
      "I have worked at a bank for two years",
    );

    // Clicking "Entrar no Dashboard" calls refreshMe() then navigates to /
    fireEvent.click(screen.getByTestId("enter-dashboard-button"));

    await waitFor(() => {
      expect(refreshMe).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/");
    });
  });
});

describe("API Client Auth, Session Cache Cleanup & Header Integration", () => {
  it("attaches Bearer token, handles 401 outside login, and maps 403 to forbidden", async () => {
    saveStoredAuthToken("stored-jwt-abc");
    const onUnauthorized = vi.fn();

    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Onboarding required" }), {
          status: 403,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Expired" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        }),
      );

    const client = createApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetcher,
      onUnauthorized,
    });

    await expect(client.fetchHomeDashboard()).rejects.toMatchObject({
      status: 403,
      kind: "forbidden",
    });

    expect(fetcher).toHaveBeenNthCalledWith(
      1,
      "http://127.0.0.1:8000/api/v1/dashboard/home",
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: "Bearer stored-jwt-abc",
        }),
      }),
    );

    await expect(client.fetchMe()).rejects.toMatchObject({
      status: 401,
      kind: "unauthorized",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(readStoredAuthToken()).toBeNull();
  });

  it("clears all ecs:session:* keys in clearAllSessionBootstrapCache", () => {
    const sampleSession = {
      session_id: "sess-1",
    } as unknown as SessionBootstrapResponse;
    saveSessionBootstrapCache(sampleSession);
    window.sessionStorage.setItem("other:key", "keep-me");

    expect(readSessionBootstrapCache("sess-1")).not.toBeNull();
    clearAllSessionBootstrapCache();
    expect(readSessionBootstrapCache("sess-1")).toBeNull();
    expect(window.sessionStorage.getItem("other:key")).toBe("keep-me");
  });

  it("renders dynamic CEFR target (A1 -> A2) and logout action in QuickSetupView and TelemetryDashboard", async () => {
    const dashboard: HomeDashboardResponse = {
      user_id: USER_ONBOARDED.user_id,
      cefr_band: "A1",
      timezone: "America/Sao_Paulo",
      gamification: {
        current_streak_days: 2,
        longest_streak_days: 5,
        total_xp: 120,
        daily_xp_today: 30,
        daily_goal_xp: 100,
        completed_today: false,
      },
      fsrs_readiness: {
        due_reviews_today: 2,
        procedural_memory_pct: 25,
        declarative_units_count: 6,
        procedural_units_count: 2,
        estimated_review_seconds: 120,
        calibration_mode: "normal",
      },
      curated_topics: [],
      due_warmup_count: 2,
      active_error_nodes_count: 2,
      procedural_units_count: 2,
      declarative_units_count: 6,
      procedural_migration_rate: 0.25,
      recommended_duration_minutes: 15,
      recommended_mode: "daily_learning",
      recommended_track: "curated_topics",
      recommended_modality: "writing",
      today_curated_topic_preview: "Daily routines",
      available_durations: [10, 15, 20, 30],
    };

    const overview: TelemetryOverviewResponse = {
      window_days: 30,
      user_id: USER_ONBOARDED.user_id,
      cefr_band: "A1",
      migration: {
        total_units: 8,
        procedural_units_count: 2,
        declarative_units_count: 6,
        migration_rate_pct: 25,
        avg_stability_days: 8.5,
        target_reached_count: 1,
      },
      recurring_gaps_30d: [],
      daily_active_minutes: [],
      total_active_minutes_window: 15,
      total_sessions_window: 1,
      gamification: dashboard.gamification,
    };

    const logoutFn = vi.fn().mockResolvedValue(undefined);
    const authValue: AuthContextValue = {
      status: "authenticated",
      user: USER_ONBOARDED,
      login: vi.fn(),
      logout: logoutFn,
      refreshMe: vi.fn(),
      updatePreferences: vi.fn(),
    };

    const { unmount } = render(
      <AuthContext.Provider value={authValue}>
        <QuickSetupView initialDashboard={dashboard} apiClient={createMockApiClient()} />
      </AuthContext.Provider>,
    );

    expect(screen.getByTestId("header-cefr-badge")).toHaveTextContent("A1 → A2");
    expect(screen.getByTestId("auth-user-display-name")).toHaveTextContent("Ana Silva");

    fireEvent.click(screen.getByTestId("logout-button"));
    await waitFor(() => {
      expect(logoutFn).toHaveBeenCalledTimes(1);
    });
    expect(mockReplace).toHaveBeenCalledWith("/login");

    unmount();

    render(
      <AuthContext.Provider value={authValue}>
        <TelemetryDashboard initialOverview={overview} apiClient={createMockApiClient()} />
      </AuthContext.Provider>,
    );

    expect(screen.getByTestId("telemetry-cefr-badge")).toHaveTextContent("CEFR A1 → A2");
    expect(screen.getByTestId("auth-user-display-name")).toHaveTextContent("Ana Silva");
  });

  it("verifies stored token on AuthProvider mount and clears token on 401", async () => {
    saveStoredAuthToken("existing-token");
    const fetchMe = vi.fn().mockResolvedValueOnce(USER_ONBOARDED);
    const apiClient1 = createMockApiClient({ fetchMe });

    const { unmount } = render(
      <AuthProvider apiClient={apiClient1}>
        <RouteGuard>
          <div data-testid="mount-ok">Dashboard Liberado</div>
        </RouteGuard>
      </AuthProvider>,
    );

    expect(await screen.findByTestId("mount-ok")).toBeInTheDocument();
    expect(fetchMe).toHaveBeenCalledTimes(1);
    unmount();

    // Now simulate expired token on mount -> clears token & redirects to /login
    saveStoredAuthToken("expired-token");
    const fetchMe401 = vi.fn().mockRejectedValueOnce(
      new ApiClientError({
        status: 401,
        kind: "unauthorized",
        message: "Expired token",
      }),
    );
    const apiClient2 = createMockApiClient({ fetchMe: fetchMe401 });

    render(
      <AuthProvider apiClient={apiClient2}>
        <RouteGuard>
          <div data-testid="mount-blocked">Não deve aparecer</div>
        </RouteGuard>
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/login");
    });
    expect(readStoredAuthToken()).toBeNull();
    expect(screen.queryByTestId("mount-blocked")).not.toBeInTheDocument();
  });

  it("redirects QuickSetupView and TelemetryDashboard to /onboarding on HTTP 403 forbidden and supports standalone render without AuthProvider", async () => {
    const forbiddenError = new ApiClientError({
      status: 403,
      kind: "forbidden",
      code: "ONBOARDING_REQUIRED",
      message: "Onboarding required",
    });

    const apiClient1 = createMockApiClient({
      fetchHomeDashboard: vi.fn().mockRejectedValue(forbiddenError),
    });

    const { unmount } = render(<QuickSetupView apiClient={apiClient1} />);
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/onboarding");
    });
    expect(screen.queryByTestId("logout-button")).not.toBeInTheDocument();

    unmount();
    mockReplace.mockReset();

    const apiClient2 = createMockApiClient({
      fetchTelemetryOverview: vi.fn().mockRejectedValue(forbiddenError),
    });

    render(<TelemetryDashboard apiClient={apiClient2} />);
    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/onboarding");
    });
    expect(screen.queryByTestId("logout-button")).not.toBeInTheDocument();
  });

  it("allows skipping CEFR placement with chosen initial band and optional TAB profile", async () => {
    const skippedUser: UserSessionDTO = {
      ...USER_ONBOARDED,
      cefr_band: "A2",
      cefr_profile: null,
      cognitive_profile: "tab_support",
    };
    const skipCefrOnboarding = vi.fn().mockResolvedValue(skippedUser);
    const apiClient = createMockApiClient({
      fetchMe: vi.fn().mockResolvedValue(USER_PENDING_ONBOARDING),
      skipCefrOnboarding,
    });
    saveStoredAuthToken("valid-jwt");

    render(
      <AuthProvider apiClient={apiClient}>
        <CefrOnboardingView apiClient={apiClient} />
      </AuthProvider>,
    );

    const skipButton = await screen.findByTestId("skip-onboarding-button");
    fireEvent.click(skipButton);

    expect(screen.getByTestId("onboarding-skip-panel")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("cancel-skip-onboarding-button"));
    expect(screen.queryByTestId("onboarding-skip-panel")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("skip-onboarding-header-button"));
    expect(screen.getByTestId("onboarding-skip-panel")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("skip-band-option-A2"));
    fireEvent.click(screen.getByTestId("tab-profile-option-tab_support"));
    fireEvent.click(screen.getByTestId("confirm-skip-onboarding-button"));

    await waitFor(() => {
      expect(skipCefrOnboarding).toHaveBeenCalledWith({
        cefr_band: "A2",
        cognitive_profile: "tab_support",
      });
    });

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/");
    });
  });
});
