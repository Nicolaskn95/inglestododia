import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DailyDiagnosticSummary } from "@/features/daily-session/DailyDiagnosticSummary";
import { FeedbackDrawer } from "@/features/daily-session/FeedbackDrawer";
import { SessionShell } from "@/features/daily-session/SessionShell";
import { TelemetryDashboard } from "@/features/telemetry/TelemetryDashboard";
import type { ApiClientPort } from "@/shared/api/client";
import type {
  DailyDiagnosticSummaryResponse,
  ReformulationVerifiedResponse,
  SessionBootstrapResponse,
  Stage1PromptResponse,
  Stage2RecastResponse,
  TelemetryOverviewResponse,
} from "@/shared/api/contracts";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
  }),
}));

const SESSION_ID = "00000000-0000-4000-8000-000000000901";
const ERROR_NODE_ID = "00000000-0000-4000-8000-000000000902";
const SCENARIO_ID = "00000000-0000-4000-8000-000000000903";
const USER_ID = "00000000-0000-4000-8000-000000000001";

const STAGE_1_NODE: Stage1PromptResponse = {
  stage: "stage_1_prompt",
  error_node_id: ERROR_NODE_ID,
  feedback_state: "prompted",
  attempt_count: 1,
  original_span: "Yesterday I go to the meeting",
  error_category: "verb_tense",
  hint_type: "metalinguistic_clue",
  hint_prompt:
    "Check the verb tense anchored by 'Yesterday'—does it reflect a completed past action?",
};

const STAGE_2_NODE: Stage2RecastResponse = {
  stage: "stage_2_recast",
  error_node_id: ERROR_NODE_ID,
  feedback_state: "recast_shown",
  attempt_count: 2,
  original_span: "Yesterday I go to the meeting",
  error_category: "verb_tense",
  target_correction: "Yesterday I went to the meeting",
  contrastive_explanation:
    "Finished events with explicit past markers like 'yesterday' require simple past instead of base present.",
  requires_original_sentence: true,
};

const VERIFIED_NODE: ReformulationVerifiedResponse = {
  stage: "verified",
  error_node_id: ERROR_NODE_ID,
  feedback_state: "reformulation_verified",
  attempt_count: 3,
  self_repaired: false,
  fsrs_rating_applied: 1,
};

const SAMPLE_SUMMARY: DailyDiagnosticSummaryResponse = {
  session_id: SESSION_ID,
  status: "completed",
  duration_minutes: 15,
  session_mode: "interview_prep",
  session_track: "tech_interview",
  modality: "writing",
  active_production_seconds: 320,
  word_count: 132,
  xp_earned_session: 75,
  migrated_to_procedural: [
    {
      unit_id: "00000000-0000-4000-8000-000000000910",
      unit_type: "active_chunk",
      canonical_text: "weigh the trade-offs",
      stability_days: 24.6,
      lapses: 0,
    },
  ],
  top_improvement_points: [
    {
      dimension: "grammar",
      title: "Tempo Verbal em marcos concluídos",
      detail: "Aplique Simple Past sempre que o evento tiver marcador temporal fechado.",
      example_span: "Yesterday I go to the meeting",
      target_form: "Yesterday I went to the meeting",
    },
    {
      dimension: "collocation",
      title: "Colocação precisa em decisões técnicas",
      detail: "Combine 'weigh' com 'the trade-offs' em vez de verbos genéricos.",
    },
  ],
  tomorrows_fsrs_plan: {
    due_tomorrow_count: 2,
    estimated_duration_seconds: 120,
    priority_items: [
      {
        unit_id: "00000000-0000-4000-8000-000000000911",
        unit_type: "error_node",
        label: "Yesterday I went to the meeting",
        due_at: "2026-12-03T12:00:00Z",
        estimated_seconds: 60,
        retrievability_pct: 84.2,
      },
    ],
  },
  gamification: {
    current_streak_days: 4,
    longest_streak_days: 7,
    total_xp: 475,
    daily_xp_today: 75,
    daily_goal_xp: 100,
    completed_today: true,
    last_active_local_date: "2026-12-02",
  },
  ingestion_report: {
    session_id: SESSION_ID,
    abandoned: false,
    error_nodes_created: 1,
    error_nodes_merged: 0,
    error_nodes_discarded: 0,
    active_chunks_created: 1,
    active_chunks_merged: 0,
    active_chunks_discarded: 0,
    online_self_repairs_counted: 0,
    episodic_summary_saved: true,
    friction_event_recorded: false,
    discard_reasons: [],
  },
  completed_at: "2026-12-02T12:15:00Z",
};

const SAMPLE_SESSION_WITH_FEEDBACK: SessionBootstrapResponse = {
  session_id: SESSION_ID,
  user_id: USER_ID,
  status: "bootstrapped",
  active_block: "feedback",
  xp_reward_estimate: 50,
  created_at: "2026-12-02T12:00:00Z",
  session_mode: "interview_prep",
  session_track: "tech_interview",
  modality: "writing",
  custom_topic: null,
  time_allocation: {
    duration_minutes: 15,
    total_seconds: 900,
    warmup_seconds: 180,
    production_seconds: 540,
    feedback_seconds: 180,
    warmup_pct: 20,
    production_pct: 60,
    feedback_pct: 20,
    warmup_item_cap: 3,
  },
  gamification: {
    current_streak_days: 3,
    longest_streak_days: 7,
    total_xp: 400,
    daily_xp_today: 25,
    daily_goal_xp: 100,
    completed_today: false,
    last_active_local_date: "2026-12-01",
  },
  warmup_items: [],
  completed_warmup_ids: [],
  production_scenario: {
    scenario_id: SCENARIO_ID,
    topic_category: "architecture",
    topic_title: "Service Caching Trade-offs",
    context_brief: "Defend your architecture trade-offs cleanly.",
    interviewer_persona: "Staff Engineer",
    opening_prompt: "Why did you pick read-through caching here?",
    follow_up_prompts: [],
    support_text: "We evaluated cache invalidation.",
    tts_style: "professional",
    cefr_target: "B2",
    noticing_annotations: {
      allow_direct_translation: false,
      max_highlighted_token_pct: 15,
      spans: [],
    },
    calibration_mode: "normal",
    consolidated_count: 0,
    target_count: 0,
    consolidated_ratio_pct: 90,
    target_ratio_pct: 10,
    i_plus_1_target_ratio: 0.1,
    target_structures: [],
  },
  watchlist_error_ids: [ERROR_NODE_ID],
  pending_error_nodes: [STAGE_1_NODE],
};

function createMockApiClient(overrides?: Partial<ApiClientPort>): ApiClientPort {
  return {
    login: vi.fn(),
    logout: vi.fn(),
    fetchMe: vi.fn(),
    updatePreferences: vi.fn(),
    submitCefrOnboarding: vi.fn(),
    fetchLatestCefrAssessment: vi.fn(),
    fetchHomeDashboard: vi.fn(),
    createSession: vi.fn(),
    fetchSession: vi.fn().mockResolvedValue(SAMPLE_SESSION_WITH_FEEDBACK),
    submitWarmupItem: vi.fn(),
    submitProductionTextTurn: vi.fn(),
    submitProductionAudioTurn: vi.fn(),
    synthesizeTts: vi.fn(),
    confirmNoticingSpan: vi.fn(),
    activateSessionNoticing: vi.fn().mockResolvedValue({
      session_id: SESSION_ID,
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
    completeSession: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
    fetchSessionSummary: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
    fetchTelemetryOverview: vi.fn(),
    ...overrides,
  };
}

describe("Slice 3 Frontend — FeedbackDrawer & DailyDiagnosticSummary", () => {
  it("runs Stage 1 hint -> Stage 2 recast -> novel sentence verification and unlocks DailyDiagnosticSummary", async () => {
    const submitFeedbackAttempt = vi
      .fn()
      .mockResolvedValueOnce(STAGE_2_NODE)
      .mockResolvedValueOnce(VERIFIED_NODE);
    const completeSession = vi.fn().mockResolvedValue(SAMPLE_SUMMARY);

    const apiClient = createMockApiClient({
      submitFeedbackAttempt,
      completeSession,
    });

    render(
      <SessionShell
        sessionId={SESSION_ID}
        initialSession={SAMPLE_SESSION_WITH_FEEDBACK}
        apiClient={apiClient}
      />,
    );

    // Stage 1: complete button is locked while pending ErrorNodes exist
    const completeBtn = screen.getByTestId("complete-session-button");
    expect(completeBtn).toBeDisabled();

    // Stage 1 does NOT leak target_correction
    expect(screen.queryByText(/Yesterday I went to the meeting/)).not.toBeInTheDocument();

    const input1 = screen.getByTestId(`feedback-attempt-textarea-${ERROR_NODE_ID}`);
    expect(input1).toHaveAttribute("spellcheck", "false");
    fireEvent.change(input1, {
      target: { value: "Yesterday I goes to the meeting quickly." },
    });
    fireEvent.click(screen.getByTestId(`feedback-submit-${ERROR_NODE_ID}`));

    await waitFor(() => {
      expect(submitFeedbackAttempt).toHaveBeenCalledTimes(1);
    });

    // Stage 2 unlocks target_correction + contrastive explanation + novel sentence prompt
    const recastBox = await screen.findByTestId(`feedback-recast-box-${ERROR_NODE_ID}`);
    expect(recastBox).toHaveTextContent("Yesterday I went to the meeting");
    expect(recastBox).toHaveTextContent(STAGE_2_NODE.contrastive_explanation);
    expect(completeBtn).toBeDisabled();

    // Stage 2: submit novel original sentence
    const input2 = screen.getByTestId(`feedback-attempt-textarea-${ERROR_NODE_ID}`);
    fireEvent.change(input2, {
      target: { value: "Last Friday I wrote the final rollout summary before dinner." },
    });
    fireEvent.click(screen.getByTestId(`feedback-submit-${ERROR_NODE_ID}`));

    await waitFor(() => {
      expect(submitFeedbackAttempt).toHaveBeenCalledTimes(2);
    });

    // ErrorNode verified -> Complete button unlocks
    await screen.findByTestId(`feedback-item-verified-${ERROR_NODE_ID}`);
    await waitFor(() => {
      expect(completeBtn).toBeEnabled();
    });

    // Trigger session completion & verify all 3 summary sections (a), (b), (c) render
    fireEvent.click(completeBtn);

    await waitFor(() => {
      expect(completeSession).toHaveBeenCalledWith(SESSION_ID, {
        force_early_exit: false,
      });
    });

    const summaryEl = await screen.findByTestId("daily-diagnostic-summary");
    expect(summaryEl).toHaveTextContent("weigh the trade-offs");
    expect(summaryEl).toHaveTextContent("Tempo Verbal em marcos concluídos");
    expect(summaryEl).toHaveTextContent("Yesterday I went to the meeting");
    expect(summaryEl).toHaveTextContent("+75 XP");
  });

  it("renders FeedbackDrawer standalone empty state cleanly with zero errors", () => {
    render(
      <FeedbackDrawer
        items={[]}
        modality="writing"
        apiClient={createMockApiClient()}
        onItemUpdated={vi.fn()}
      />,
    );

    expect(screen.getByTestId("feedback-empty-card")).toHaveTextContent(
      /Nenhuma pista pendente nesta sessão/i,
    );
  });

  it("renders DailyDiagnosticSummary with empty migrations and 1..3 points cleanly", () => {
    render(
      <DailyDiagnosticSummary
        summary={SAMPLE_SUMMARY}
        onStartNewSession={vi.fn()}
      />,
    );

    const card = screen.getByTestId("daily-diagnostic-summary");
    expect(card).toHaveTextContent("24.6 dias");
    expect(card).toHaveTextContent("Plano FSRS de Amanhã");
    expect(card).toHaveTextContent("Retenção ~84.2%");
  });
});

describe("Slice 4 Frontend — TelemetryDashboard", () => {
  it("loads 30-day overview on mount and refetches when switching to 7-day window", async () => {
    const overview30: TelemetryOverviewResponse = {
      window_days: 30,
      user_id: USER_ID,
      cefr_band: "B2",
      migration: {
        total_units: 10,
        procedural_units_count: 4,
        declarative_units_count: 6,
        migration_rate_pct: 40,
        avg_stability_days: 14.5,
        target_reached_count: 4,
      },
      recurring_gaps_30d: [
        {
          error_category: "verb_tense",
          occurrence_count: 5,
          active_count: 2,
          procedural_count: 1,
          avg_difficulty: 6.4,
        },
      ],
      daily_active_minutes: [
        {
          local_date: "2026-12-02",
          active_minutes: 15,
          speaking_minutes: 10,
          writing_minutes: 5,
          sessions_count: 1,
          xp_earned: 75,
        },
      ],
      total_active_minutes_window: 15,
      total_sessions_window: 1,
      gamification: SAMPLE_SUMMARY.gamification,
    };
    const overview7: TelemetryOverviewResponse = {
      ...overview30,
      window_days: 7,
    };

    const fetchTelemetryOverview = vi
      .fn()
      .mockResolvedValueOnce(overview30)
      .mockResolvedValueOnce(overview7);

    const apiClient = createMockApiClient({ fetchTelemetryOverview });

    render(<TelemetryDashboard apiClient={apiClient} />);

    await waitFor(() => {
      expect(fetchTelemetryOverview).toHaveBeenCalledWith(30, expect.anything());
    });

    expect(await screen.findByTestId("telemetry-migration-card")).toHaveTextContent("40.0%");
    expect(screen.getByTestId("telemetry-gap-verb_tense")).toHaveTextContent("5 ocorrências");
    expect(screen.getByTestId("telemetry-day-2026-12-02")).toHaveTextContent("15.0 min");

    fireEvent.click(screen.getByTestId("telemetry-window-7"));

    await waitFor(() => {
      expect(fetchTelemetryOverview).toHaveBeenCalledWith(7, expect.anything());
    });
  });
});
