import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthContext, AuthProvider, useAuth, type AuthContextValue } from "@/features/auth/AuthContext";
import { saveStoredAuthToken } from "@/features/auth/token-storage";
import { FeedbackDrawer } from "@/features/daily-session/FeedbackDrawer";
import { QuickSetupView } from "@/features/daily-session/QuickSetupView";
import { SessionShell } from "@/features/daily-session/SessionShell";
import {
  calculateTimeAllocation,
  estimateSessionXp,
  validateSessionSetup,
} from "@/features/daily-session/setup-rules";
import { CefrOnboardingView } from "@/features/onboarding/CefrOnboardingView";
import { CefrResultCard } from "@/features/onboarding/CefrResultCard";
import { SpeakingStudio } from "@/features/speaking-studio/SpeakingStudio";
import { WritingEditorSurface } from "@/features/writing-editor/WritingEditorSurface";
import { createApiClient, type ApiClientPort } from "@/shared/api/client";
import {
  DURATION_OPTIONS,
  TAB_DURATION_OPTIONS,
  type CefrOnboardingResponse,
  type HomeDashboardResponse,
  type SessionBootstrapResponse,
  type Stage1PromptResponse,
  type Stage2RecastResponse,
  type TabSessionAdaptationDTO,
  type UserSessionDTO,
} from "@/shared/api/contracts";

const mockPush = vi.fn();
const mockReplace = vi.fn();
const mockRouter = {
  push: mockPush,
  replace: mockReplace,
};

vi.mock("next/navigation", () => ({
  useRouter: () => mockRouter,
  usePathname: () => "/onboarding",
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  mockPush.mockReset();
  mockReplace.mockReset();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

const USER_STANDARD: UserSessionDTO = {
  user_id: "00000000-0000-4000-8000-000000000021",
  username: "lucas.mendes",
  display_name: "Lucas Mendes",
  onboarding_completed: true,
  cefr_band: "B1",
  timezone: "America/Sao_Paulo",
  cefr_profile: null,
  cognitive_profile: "standard",
};

const USER_TAB: UserSessionDTO = {
  ...USER_STANDARD,
  cognitive_profile: "tab_support",
};

const SAMPLE_CEFR_RESULT: CefrOnboardingResponse = {
  assessment_id: "00000000-0000-4000-8000-000000000511",
  user_id: USER_STANDARD.user_id,
  input_modality: "text",
  assessed_at: "2026-12-03T12:00:00Z",
  onboarding_completed: true,
  persisted_error_nodes_count: 1,
  assessment: {
    cefr_level: "B1",
    numeric_score: 56,
    confidence_score: 0.85,
    word_count: 52,
    criteria_breakdown: {
      lexical_range: { level: "B1", score: 58, evidence: "Good everyday range." },
      grammatical_accuracy: { level: "B1", score: 54, evidence: "Minor tense slips." },
      syntactic_complexity: { level: "B1", score: 56, evidence: "Uses subordinate clauses." },
      coherence_and_cohesion: { level: "B1", score: 57, evidence: "Clear logical progression." },
    },
    gating_caps_triggered: [],
    detected_errors: [],
    next_focus_pt: "Praticar conectivos de contraste e tempo verbal passado.",
  },
};

const SAMPLE_TAB_ADAPTATION: TabSessionAdaptationDTO = {
  enabled: true,
  energy_mood_state: "low_energy",
  single_category_focus: "Rotina & Prioridades",
  sentence_starters: [
    "Today I focused first on...",
    "One calm step I took was...",
  ],
  semantic_clusters: [
    {
      category_label: "Ações do dia",
      items: ["prioritize", "organize", "review", "deliver", "extra_fifth_hidden"],
    },
    {
      category_label: "Conectivos calmos",
      items: ["first", "then", "because"],
    },
  ],
  gentle_hint_support: true,
  hide_countdown_timer: true,
  enable_mindfulness_anchor: true,
  single_channel_recommended: true,
  break_checkpoint_after_sec: 5,
  pacing_guard_active: true,
  max_new_units_today: 2,
  compassionate_streak_grace_days: 2,
  guidance_message_pt: "Ritmo gentil hoje: foco em uma ideia por vez, sem pressa.",
};

const BASE_DASHBOARD: HomeDashboardResponse = {
  user_id: USER_STANDARD.user_id,
  cefr_band: "B1",
  timezone: "America/Sao_Paulo",
  gamification: {
    current_streak_days: 3,
    longest_streak_days: 6,
    total_xp: 180,
    daily_xp_today: 20,
    daily_goal_xp: 100,
    completed_today: false,
    streak_protected_by_grace: false,
  },
  fsrs_readiness: {
    due_reviews_today: 2,
    procedural_memory_pct: 30,
    declarative_units_count: 7,
    procedural_units_count: 3,
    estimated_review_seconds: 120,
    calibration_mode: "normal",
  },
  curated_topics: [],
  due_warmup_count: 2,
  active_error_nodes_count: 1,
  procedural_units_count: 3,
  declarative_units_count: 7,
  procedural_migration_rate: 0.3,
  recommended_duration_minutes: 15,
  recommended_mode: "daily_learning",
  recommended_track: "curated_topics",
  recommended_modality: "writing",
  today_curated_topic_preview: "Daily priorities",
  available_durations: [10, 15, 20, 30],
  cognitive_profile: "standard",
  tab_adaptations: null,
};

const SAMPLE_SESSION_TAB: SessionBootstrapResponse = {
  session_id: "00000000-0000-4000-8000-000000000777",
  user_id: USER_STANDARD.user_id,
  status: "in_progress",
  active_block: "production",
  xp_reward_estimate: 60,
  created_at: "2026-12-03T12:00:00Z",
  session_mode: "daily_learning",
  session_track: "curated_topics",
  modality: "writing",
  custom_topic: null,
  time_allocation: {
    duration_minutes: 20,
    total_seconds: 1200,
    warmup_seconds: 240,
    production_seconds: 720,
    feedback_seconds: 240,
    warmup_pct: 20,
    production_pct: 60,
    feedback_pct: 20,
    warmup_item_cap: 4,
  },
  gamification: BASE_DASHBOARD.gamification,
  warmup_items: [],
  completed_warmup_ids: [],
  production_scenario: {
    scenario_id: "00000000-0000-4000-8000-000000000778",
    topic_category: "everyday_life",
    topic_title: "Calm Morning Priorities",
    context_brief: "Describe one priority you organized calmly today.",
    interviewer_persona: "Supportive Conversation Partner",
    opening_prompt: "What was the first thing you decided to prioritize today?",
    follow_up_prompts: [],
    support_text: "",
    tts_style: "warm, steady",
    cefr_target: "B1",
    noticing_annotations: {
      allow_direct_translation: false,
      max_highlighted_token_pct: 15,
      spans: [],
    },
    calibration_mode: "downshift",
    consolidated_count: 9,
    target_count: 1,
    consolidated_ratio_pct: 90,
    target_ratio_pct: 10,
    i_plus_1_target_ratio: 0.1,
    target_structures: [],
    word_count_target: { min_words: 40, max_words: 120 },
    turn_duration_target_sec: { min_sec: 30, max_sec: 90 },
  },
  watchlist_error_ids: [],
  pending_error_nodes: [],
  cognitive_profile: "tab_support",
  energy_mood_state: "low_energy",
  tab_adaptations: SAMPLE_TAB_ADAPTATION,
};

function createMockApiClient(overrides?: Partial<ApiClientPort>): ApiClientPort {
  return {
    login: vi.fn(),
    logout: vi.fn().mockResolvedValue({ logged_out: true }),
    fetchMe: vi.fn().mockResolvedValue(USER_STANDARD),
    updatePreferences: vi.fn().mockResolvedValue(USER_TAB),
    submitCefrOnboarding: vi.fn().mockResolvedValue(SAMPLE_CEFR_RESULT),
    fetchLatestCefrAssessment: vi.fn(),
    fetchHomeDashboard: vi.fn().mockResolvedValue(BASE_DASHBOARD),
    createSession: vi.fn().mockResolvedValue(SAMPLE_SESSION_TAB),
    fetchSession: vi.fn().mockResolvedValue(SAMPLE_SESSION_TAB),
    submitWarmupItem: vi.fn(),
    submitProductionTextTurn: vi.fn(),
    submitProductionAudioTurn: vi.fn(),
    synthesizeTts: vi.fn(),
    confirmNoticingSpan: vi.fn(),
    activateSessionNoticing: vi.fn().mockResolvedValue({
      session_id: SAMPLE_SESSION_TAB.session_id,
      remaining_seconds_by_span: {},
    }),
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

describe("TAB Contracts, HTTP Client & Setup Rules", () => {
  it("v2: offers 5 min to every profile in DURATION_OPTIONS and setup-rules", () => {
    expect(DURATION_OPTIONS).toEqual([5, 10, 15, 20, 30]);
    expect(TAB_DURATION_OPTIONS).toEqual([5, 10, 15, 20, 30]);

    const alloc5 = calculateTimeAllocation(5);
    expect(alloc5).toEqual({
      duration_minutes: 5,
      total_seconds: 300,
      warmup_seconds: 60,
      production_seconds: 180,
      feedback_seconds: 60,
      warmup_pct: 20,
      production_pct: 60,
      feedback_pct: 20,
      warmup_item_cap: 2,
    });
    expect(estimateSessionXp(5)).toBe(20);

    const microPayload = {
      duration_minutes: 5 as const,
      session_mode: "daily_learning" as const,
      session_track: "curated_topics" as const,
      modality: "writing" as const,
    };
    expect(validateSessionSetup(microPayload).valid).toBe(true);
    expect(validateSessionSetup(microPayload, { allowMicroDuration: true })).toEqual({
      valid: true,
    });
  });

  it("sends PATCH /api/v1/auth/preferences with Bearer JWT and updates AuthContext user state", async () => {
    saveStoredAuthToken("tab-jwt-token");
    const fetcher = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(USER_TAB), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    const client = createApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetcher,
    });

    const updated = await client.updatePreferences({ cognitive_profile: "tab_support" });
    expect(updated.cognitive_profile).toBe("tab_support");
    expect(fetcher).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/v1/auth/preferences",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ cognitive_profile: "tab_support" }),
        headers: expect.objectContaining({
          Authorization: "Bearer tab-jwt-token",
        }),
      }),
    );

    function AuthPreferenceProbe() {
      const { user, updatePreferences } = useAuth();
      return (
        <div>
          <span data-testid="probe-profile">{user?.cognitive_profile ?? "none"}</span>
          <button
            type="button"
            data-testid="probe-update-btn"
            onClick={() => void updatePreferences("tab_support")}
          >
            Atualizar
          </button>
        </div>
      );
    }

    const mockApi = createMockApiClient({
      fetchMe: vi.fn().mockResolvedValue(USER_STANDARD),
      updatePreferences: vi.fn().mockResolvedValue(USER_TAB),
    });

    render(
      <AuthProvider apiClient={mockApi}>
        <AuthPreferenceProbe />
      </AuthProvider>,
    );

    expect(await screen.findByTestId("probe-profile")).toHaveTextContent("standard");
    fireEvent.click(screen.getByTestId("probe-update-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("probe-profile")).toHaveTextContent("tab_support");
    });
  });
});

describe("Post-CEFR TAB Onboarding Choice", () => {
  it("renders TAB option after CEFR result and persists updatePreferences('tab_support') before refreshMe() and navigation", async () => {
    const callOrder: string[] = [];
    const updatePreferences = vi.fn(async (profile) => {
      callOrder.push(`updatePreferences:${profile}`);
      return { ...USER_STANDARD, cognitive_profile: profile };
    });
    const refreshMe = vi.fn(async () => {
      callOrder.push("refreshMe");
      return USER_TAB;
    });

    const authValue: AuthContextValue = {
      status: "authenticated",
      user: { ...USER_STANDARD, onboarding_completed: false, cefr_band: null },
      login: vi.fn(),
      logout: vi.fn(),
      refreshMe,
      updatePreferences,
    };

    const apiClient = createMockApiClient();

    render(
      <AuthContext.Provider value={authValue}>
        <CefrOnboardingView apiClient={apiClient} />
      </AuthContext.Provider>,
    );

    fireEvent.change(screen.getByTestId("onboarding-response-textarea"), {
      target: {
        value:
          "Hello, my name is Lucas and I work with software teams every morning while preparing for English interviews.",
      },
    });
    fireEvent.click(screen.getByTestId("onboarding-submit-button"));

    expect(await screen.findByTestId("tab-onboarding-choice-card")).toBeInTheDocument();

    const standardRadio = screen.getByTestId("tab-profile-option-standard");
    const tabRadio = screen.getByTestId("tab-profile-option-tab_support");
    expect(standardRadio).toHaveAttribute("aria-checked", "true");
    expect(tabRadio).toHaveAttribute("aria-checked", "false");

    fireEvent.click(tabRadio);
    expect(tabRadio).toHaveAttribute("aria-checked", "true");

    fireEvent.click(screen.getByTestId("enter-dashboard-button"));

    await waitFor(() => {
      expect(updatePreferences).toHaveBeenCalledWith("tab_support");
      expect(refreshMe).toHaveBeenCalledTimes(1);
      expect(mockPush).toHaveBeenCalledWith("/");
    });
    expect(callOrder).toEqual(["updatePreferences:tab_support", "refreshMe"]);
  });

  it("keeps CefrResultCard backwards-compatible when onEnterDashboard accepts zero args", () => {
    const onEnterDashboard = vi.fn();
    render(
      <CefrResultCard result={SAMPLE_CEFR_RESULT} onEnterDashboard={onEnterDashboard} />,
    );
    fireEvent.click(screen.getByTestId("enter-dashboard-button"));
    expect(onEnterDashboard).toHaveBeenCalledWith("standard");
  });
});

describe("QuickSetupView — Standard vs TAB Support Mode", () => {
  it("keeps standard profile uncluttered without MoodEnergyCheckIn (5 min card for all), and toggles cleanly to TAB support", async () => {
    const updatePreferences = vi.fn().mockResolvedValue(USER_TAB);
    const apiClient = createMockApiClient({ updatePreferences });

    render(
      <QuickSetupView initialDashboard={BASE_DASHBOARD} apiClient={apiClient} />,
    );

    expect(screen.getByTestId("tab-profile-toggle")).toHaveTextContent("Fluxo Padrão");
    expect(screen.queryByTestId("mood-energy-checkin")).not.toBeInTheDocument();
    expect(screen.getByTestId("duration-option-5")).toBeInTheDocument();
    expect(screen.queryByTestId("tab-streak-grace-banner")).not.toBeInTheDocument();
    expect(screen.queryByTestId("tab-pacing-guard-banner")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("tab-profile-toggle"));

    await waitFor(() => {
      expect(updatePreferences).toHaveBeenCalledWith({
        cognitive_profile: "tab_support",
      });
    });

    expect(screen.getByTestId("tab-profile-toggle")).toHaveTextContent("Suporte TAB Ativo");
    expect(screen.getByTestId("mood-energy-checkin")).toBeInTheDocument();
    expect(screen.getByTestId("duration-option-5")).toBeInTheDocument();
  });

  it("renders MoodEnergyCheckIn, 5 min option, streak grace and pacing banners in tab_support and submits energy_mood_state", async () => {
    const createSession = vi.fn().mockResolvedValue(SAMPLE_SESSION_TAB);
    const tabDashboard: HomeDashboardResponse = {
      ...BASE_DASHBOARD,
      cognitive_profile: "tab_support",
      available_durations: [5, 10, 15, 20, 30],
      gamification: {
        ...BASE_DASHBOARD.gamification,
        streak_protected_by_grace: true,
      },
      tab_adaptations: SAMPLE_TAB_ADAPTATION,
    };

    render(
      <QuickSetupView
        initialDashboard={tabDashboard}
        apiClient={createMockApiClient({ createSession })}
      />,
    );

    expect(screen.getByTestId("tab-streak-grace-banner")).toBeInTheDocument();
    expect(screen.getByTestId("tab-pacing-guard-banner")).toBeInTheDocument();
    expect(screen.getByTestId("mood-energy-checkin")).toBeInTheDocument();
    expect(screen.getByTestId("duration-option-5")).toHaveTextContent("Entrada suave");

    fireEvent.click(screen.getByTestId("energy-mood-accelerated"));
    fireEvent.click(screen.getByTestId("duration-option-5"));
    fireEvent.click(screen.getByTestId("start-session-button"));

    await waitFor(() => {
      expect(createSession).toHaveBeenCalledWith(
        expect.objectContaining({
          duration_minutes: 5,
          energy_mood_state: "accelerated",
        }),
      );
    });
  });
});

describe("SessionShell, WritingEditorSurface, SpeakingStudio & FeedbackDrawer — TAB Adaptations", () => {
  it("renders MindfulnessAnchorCard, calm progress indicator, break checkpoint (>=20 min), and CognitiveAidPanel only in tab_support", async () => {
    vi.useFakeTimers();

    render(
      <SessionShell
        sessionId={SAMPLE_SESSION_TAB.session_id}
        initialSession={SAMPLE_SESSION_TAB}
        apiClient={createMockApiClient()}
      />,
    );

    // Calm progress indicator replaces countdown timer
    expect(screen.getByTestId("calm-progress-indicator")).toBeInTheDocument();
    expect(screen.queryByTestId("session-timer-pill")).not.toBeInTheDocument();

    // Mindfulness anchor appears at Block 2 entry and can be skipped
    expect(screen.getByTestId("mindfulness-anchor-card")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("mindfulness-skip-button"));
    expect(screen.queryByTestId("mindfulness-anchor-card")).not.toBeInTheDocument();

    // CognitiveAidPanel renders capped clusters (<= 4 items), click-to-reveal cue, reminder, and inserts sentence starter
    expect(screen.getByTestId("cognitive-aid-panel")).toBeInTheDocument();
    expect(screen.getByTestId("tab-metacognitive-reminder")).toHaveTextContent(
      /Pausar e revisar evidências antes de enviar/i,
    );
    expect(screen.queryByTestId("cluster-item-extra_fifth_hidden")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("cluster-item-prioritize"));
    expect(screen.getByTestId("semantic-cluster-contextual-hint")).toHaveTextContent(
      "prioritize",
    );

    fireEvent.click(screen.getByTestId("sentence-starter-0"));
    const textarea = screen.getByTestId("writing-editor-textarea") as HTMLTextAreaElement;
    expect(textarea.value).toContain("Today I focused first on...");

    // Writing target word updates produced words list visually
    fireEvent.change(textarea, {
      target: { value: "Today I focused first on how to prioritize my tasks." },
    });
    expect(screen.getByTestId("tab-produced-words-list")).toHaveTextContent("prioritize");

    // Advance timer past break_checkpoint_after_sec (5s) in 20 min session -> shows break invitation
    act(() => {
      vi.advanceTimersByTime(6000);
    });
    expect(screen.getByTestId("tab-break-checkpoint-card")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("tab-break-dismiss-button"));
    expect(screen.queryByTestId("tab-break-checkpoint-card")).not.toBeInTheDocument();
  });

  it("keeps standard WritingEditorSurface and SpeakingStudio clean without CognitiveAidPanel, and hides countdown urgency in TAB SpeakingStudio", () => {
    const { unmount } = render(
      <WritingEditorSurface
        promptHint="Describe your day."
        minWords={40}
        maxWords={120}
      />,
    );
    expect(screen.queryByTestId("cognitive-aid-panel")).not.toBeInTheDocument();
    unmount();

    render(
      <SpeakingStudio
        sessionId={SAMPLE_SESSION_TAB.session_id}
        scenario={SAMPLE_SESSION_TAB.production_scenario}
        sessionTrack="curated_topics"
        tabAdaptation={SAMPLE_TAB_ADAPTATION}
        apiClient={createMockApiClient()}
      />,
    );

    expect(screen.getByTestId("cognitive-aid-panel")).toBeInTheDocument();
    expect(screen.getByTestId("recording-calm-indicator")).toBeInTheDocument();
    expect(screen.queryByTestId("recording-timer")).not.toBeInTheDocument();
  });

  it("displays supportive_note_pt and clickable word_bank_cues in FeedbackDrawer when present", () => {
    const stage1WithTab: Stage1PromptResponse = {
      stage: "stage_1_prompt",
      error_node_id: "err-tab-1",
      feedback_state: "prompted",
      attempt_count: 1,
      original_span: "Yesterday I organize my desk",
      error_category: "verb_tense",
      hint_type: "metalinguistic_clue",
      hint_prompt: "Check the past marker 'Yesterday' before the verb.",
      supportive_note_pt: "Tudo bem fazer pausas — tente ajustar apenas o tempo do verbo com calma.",
      word_bank_cues: ["Yesterday", "organized"],
    };

    render(
      <FeedbackDrawer
        items={[stage1WithTab]}
        modality="writing"
        apiClient={createMockApiClient()}
        onItemUpdated={vi.fn()}
      />,
    );

    expect(screen.getByTestId("feedback-supportive-note-err-tab-1")).toHaveTextContent(
      "Tudo bem fazer pausas",
    );
    expect(screen.getByTestId("feedback-word-bank-err-tab-1")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("feedback-word-cue-err-tab-1-1"));
    const textarea = screen.getByTestId(
      "feedback-attempt-textarea-err-tab-1",
    ) as HTMLTextAreaElement;
    expect(textarea.value).toContain("organized");
  });

  it("displays PT-BR translation, spoken model card, and TTS pronunciation triggers for CEFR A1 speaking", async () => {
    const synthesizeTts = vi
      .fn()
      .mockResolvedValue(new Blob([new Uint8Array([82, 73, 70, 70])], { type: "audio/wav" }));
    const a1Adaptation: TabSessionAdaptationDTO = {
      ...SAMPLE_TAB_ADAPTATION,
      cefr_band: "A1",
      show_l1_gloss: true,
      sentence_starters: ["Hello, my name is ...", "I like ... because it is ..."],
      semantic_clusters: [
        {
          category_label: "Para Começar a Frase (A1)",
          items: ["I am", "I work"],
        },
      ],
      item_hints: {
        "Hello, my name is ...": 'Significa: "Olá, meu nome é ..." · Ex.: "Hello, my name is Flávia."',
        "I work": 'Significa: "Eu trabalho" · Ex.: "I work from home."',
      },
    };

    render(
      <SpeakingStudio
        sessionId={SAMPLE_SESSION_TAB.session_id}
        scenario={SAMPLE_SESSION_TAB.production_scenario}
        sessionTrack="curated_topics"
        tabAdaptation={a1Adaptation}
        apiClient={createMockApiClient({ synthesizeTts })}
      />,
    );

    fireEvent.click(screen.getByTestId("sentence-starter-0"));
    expect(screen.getByTestId("speaking-starter-card")).toHaveTextContent(
      'Significa: "Olá, meu nome é ..."',
    );

    fireEvent.click(screen.getByTestId("speak-starter-button"));
    await waitFor(() => {
      expect(synthesizeTts).toHaveBeenCalledWith(SAMPLE_SESSION_TAB.session_id, {
        text: "Hello, my name is Flávia.",
        persona: "daily_partner",
      });
    });

    fireEvent.click(screen.getByTestId("cluster-item-I work"));
    expect(screen.getByTestId("semantic-cluster-contextual-hint")).toHaveTextContent(
      'Significa: "Eu trabalho"',
    );

    fireEvent.click(screen.getByTestId("speak-cluster-item-button"));
    await waitFor(() => {
      expect(synthesizeTts).toHaveBeenCalledWith(SAMPLE_SESSION_TAB.session_id, {
        text: "I work from home.",
        persona: "daily_partner",
      });
    });
  });

  it("preserves draft, word_bank_cues, supportive_note_pt, and shows feedback_note on Stage 2 retry", async () => {
    const stage2Initial: Stage2RecastResponse = {
      stage: "stage_2_recast",
      error_node_id: "err-stage2",
      feedback_state: "recast_shown",
      attempt_count: 2,
      original_span: "like drink",
      error_category: "morphological_inflection",
      target_correction: "like drinking",
      contrastive_explanation: "Verbs following like often take the gerund or infinitive form.",
      requires_original_sentence: true,
      supportive_note_pt: "Veja a Forma Natural acima e clique em um início abaixo para começar.",
      word_bank_cues: ["Every day I", "On weekends I"],
    };

    const stage2Retry: Stage2RecastResponse = {
      ...stage2Initial,
      attempt_count: 3,
      feedback_note: "Sua frase precisa ter pelo menos 5 palavras em inglês (você enviou 4).",
    };

    const submitFeedbackAttempt = vi.fn().mockResolvedValue(stage2Retry);
    const onItemUpdated = vi.fn();

    render(
      <FeedbackDrawer
        items={[stage2Initial]}
        modality="speaking"
        apiClient={createMockApiClient({ submitFeedbackAttempt })}
        onItemUpdated={onItemUpdated}
      />,
    );

    fireEvent.click(screen.getByTestId("feedback-word-cue-err-stage2-0"));
    const textarea = screen.getByTestId(
      "feedback-attempt-textarea-err-stage2",
    ) as HTMLTextAreaElement;
    expect(textarea.value).toBe("Every day I ");

    fireEvent.change(textarea, { target: { value: "Every day I like" } });
    fireEvent.click(screen.getByTestId("feedback-submit-err-stage2"));

    await waitFor(() => {
      expect(submitFeedbackAttempt).toHaveBeenCalledTimes(1);
    });

    expect(screen.getByTestId("feedback-error-err-stage2")).toHaveTextContent("5 palavras");
    // Retry in Stage 2 must NOT erase what the learner already typed
    expect(textarea.value).toBe("Every day I like");
    expect(screen.getByTestId("feedback-word-bank-err-stage2")).toBeInTheDocument();
  });
});
