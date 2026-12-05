import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuickSetupView } from "@/features/daily-session/QuickSetupView";
import { MusicStudioView } from "@/features/music-studio";
import type { ApiClientPort } from "@/shared/api/client";
import type {
  HomeDashboardResponse,
  MusicAttemptResponse,
  MusicCatalogResponse,
  MusicCurateResponse,
  MusicPracticeResponse,
} from "@/shared/api/contracts";

const mockPush = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: mockPush,
    replace: vi.fn(),
  }),
  usePathname: () => "/music",
}));

afterEach(() => {
  cleanup();
  mockPush.mockReset();
  vi.restoreAllMocks();
});

const SAMPLE_CATALOG: MusicCatalogResponse = {
  youtube_api_configured: false,
  cefr_band: "A1",
  tab_mode_active: true,
  tab_recommended_excerpt_cap: 2,
  tab_break_interval: 2,
  gamification: {
    current_streak_days: 3,
    longest_streak_days: 5,
    total_xp: 120,
    daily_xp_today: 20,
    daily_goal_xp: 100,
    completed_today: false,
    last_active_local_date: "2026-12-03",
    streak_protected_by_grace: true,
  },
  tracks: [
    {
      track_id: "30000000-0000-4000-8000-000000000101",
      video_id: "LanCLS_hIo4",
      title: "Three Little Birds (With Lyrics)",
      artist: "Bob Marley & The Wailers",
      channel_title: "YouTube Curated Audio",
      thumbnail_url: "https://i.ytimg.com/vi/LanCLS_hIo4/hqdefault.jpg",
      duration_seconds: 320,
      embeddable: true,
      cefr_band: "A1",
      source: "seed_catalog",
      excerpts: [
        {
          excerpt_id: "40000000-0000-4000-8000-000000000101",
          track_id: "30000000-0000-4000-8000-000000000101",
          video_id: "LanCLS_hIo4",
          cefr_band: "A1",
          startSeconds: 13.21,
          endSeconds: 23.5,
          lines: [
            { time: 15.21, text: "Don't worry about a thing" },
            { time: 20.95, text: "'Cause every little thing gonna be alright" },
          ],
          target_phrase: "worry about",
          target_type: "phrasal_verb",
          target_register: "informal",
          spokenToStandard: [],
          challenge: {
            question: "O que significa 'worry about' no trecho?",
            options: [
              "Não se preocupar com nada.",
              "Correr rápido.",
              "Evitar pessoas.",
            ],
          },
          completed: false,
          last_is_correct: null,
          saved_fsrs_unit_id: null,
          practice_completed: false,
          practice_sentence: "",
        },
        {
          excerpt_id: "40000000-0000-4000-8000-000000000102",
          track_id: "30000000-0000-4000-8000-000000000101",
          video_id: "LanCLS_hIo4",
          cefr_band: "A1",
          startSeconds: 34.62,
          endSeconds: 46.0,
          lines: [{ time: 36.62, text: "Rise up this morning, smile with the rising sun" }],
          target_phrase: "rise up",
          target_type: "phrasal_verb",
          target_register: "neutral",
          spokenToStandard: [],
          challenge: {
            question: "O que significa 'rise up'?",
            options: ["Levantar-se ao amanhecer.", "Subir numa árvore.", "Aumentar o som."],
          },
          completed: false,
          last_is_correct: null,
          saved_fsrs_unit_id: null,
          practice_completed: false,
          practice_sentence: "",
        },
      ],
    },
  ],
};

function createMusicMockClient(
  overrides?: Partial<ApiClientPort>,
): ApiClientPort {
  return {
    login: vi.fn(),
    logout: vi.fn(),
    fetchMe: vi.fn(),
    updatePreferences: vi.fn(),
    submitCefrOnboarding: vi.fn(),
    fetchLatestCefrAssessment: vi.fn(),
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
    fetchMusicCatalog: vi.fn().mockResolvedValue(SAMPLE_CATALOG),
    submitMusicAttempt: vi.fn(),
    submitMusicPractice: vi.fn(),
    curateMusicTrack: vi.fn(),
    ...overrides,
  };
}

describe("Music Immersion Studio UI", () => {
  it("renders short excerpt lines, TAB calming banner, reveals Focus on Form + FSRS, and triggers break card after 2 solved excerpts", async () => {
    const attempt1: MusicAttemptResponse = {
      excerpt_id: "40000000-0000-4000-8000-000000000101",
      is_correct: true,
      selected_index: 0,
      correct_index: 0,
      context_clue: "O trecho seguinte afirma 'gonna be alright'.",
      form_note: "'Worry about' indica preocupar-se com algo.",
      spoken_to_standard: [
        { spoken: "'Cause", standard: "because" },
        { spoken: "gonna", standard: "going to" },
      ],
      xp_awarded: 15,
      fsrs_unit_id: "unit-fsrs-1",
      fsrs_skipped_reason: null,
      gamification: {
        ...SAMPLE_CATALOG.gamification,
        total_xp: 135,
      },
    };
    const attempt2: MusicAttemptResponse = {
      ...attempt1,
      excerpt_id: "40000000-0000-4000-8000-000000000102",
      spoken_to_standard: [],
      gamification: {
        ...SAMPLE_CATALOG.gamification,
        total_xp: 150,
      },
    };
    const practiceResp: MusicPracticeResponse = {
      excerpt_id: "40000000-0000-4000-8000-000000000101",
      accepted: true,
      feedback_pt: "Boa frase! Fortalecida no FSRS.",
      xp_awarded: 10,
      fsrs_unit_id: "unit-fsrs-1",
      gamification: {
        ...SAMPLE_CATALOG.gamification,
        total_xp: 145,
      },
    };

    const submitMusicAttempt = vi
      .fn()
      .mockResolvedValueOnce(attempt1)
      .mockResolvedValueOnce(attempt2);
    const submitMusicPractice = vi.fn().mockResolvedValue(practiceResp);

    render(
      <MusicStudioView
        initialCatalog={SAMPLE_CATALOG}
        apiClient={createMusicMockClient({ submitMusicAttempt, submitMusicPractice })}
      />,
    );

    expect(screen.getByTestId("music-tab-guidance-banner")).toBeInTheDocument();
    expect(screen.getByTestId("music-excerpt-lines")).toHaveTextContent("Don't worry about a thing");
    expect(screen.queryByTestId("music-challenge-reveal")).not.toBeInTheDocument();

    // Solve excerpt 1
    fireEvent.click(screen.getByTestId("music-option-0"));
    await waitFor(() => {
      expect(submitMusicAttempt).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByTestId("music-context-clue")).toHaveTextContent("gonna be alright");
    expect(screen.getByTestId("music-spoken-to-standard")).toHaveTextContent("going to");
    expect(screen.getByTestId("music-fsrs-saved-badge")).toBeInTheDocument();

    // Optional practice shadowing button works gently
    fireEvent.click(screen.getByTestId("music-shadowing-button"));
    await waitFor(() => {
      expect(submitMusicPractice).toHaveBeenCalledWith(
        "40000000-0000-4000-8000-000000000101",
        { mode: "shadowing" },
      );
    });
    expect(await screen.findByTestId("music-practice-feedback")).toHaveTextContent("Fortalecida");

    // Solve excerpt 2 -> triggers TAB break card after 2 excerpts
    fireEvent.click(screen.getByTestId("music-excerpt-tab-1"));
    fireEvent.click(screen.getByTestId("music-option-0"));
    expect(await screen.findByTestId("music-tab-break-card")).toBeInTheDocument();
  });

  it("supports custom track curation and Home QuickSetupView navigation to /music", async () => {
    const curatedResp: MusicCurateResponse = {
      lrc_source: "manual",
      newly_generated_count: 1,
      track: {
        ...SAMPLE_CATALOG.tracks[0],
        track_id: "30000000-0000-4000-8000-000000000999",
        video_id: "hwZNL7QVJjE",
        title: "Stand By Me (Audio)",
        artist: "Ben E. King",
        excerpts: [
          {
            ...SAMPLE_CATALOG.tracks[0].excerpts[0],
            excerpt_id: "40000000-0000-4000-8000-000000000999",
            track_id: "30000000-0000-4000-8000-000000000999",
            video_id: "hwZNL7QVJjE",
            target_phrase: "stand by me",
          },
        ],
      },
    };
    const curateMusicTrack = vi.fn().mockResolvedValue(curatedResp);

    const { unmount } = render(
      <MusicStudioView
        initialCatalog={SAMPLE_CATALOG}
        apiClient={createMusicMockClient({ curateMusicTrack })}
      />,
    );

    fireEvent.click(screen.getByTestId("music-curator-toggle"));
    fireEvent.change(screen.getByTestId("music-curate-url-input"), {
      target: { value: "https://www.youtube.com/watch?v=hwZNL7QVJjE" },
    });
    fireEvent.change(screen.getByTestId("music-curate-lrc-textarea"), {
      target: { value: "[00:40.46] Just as long as you stand\n[00:44.65] Stand by me" },
    });
    fireEvent.click(screen.getByTestId("music-curate-submit"));

    await waitFor(() => {
      expect(curateMusicTrack).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByTestId("music-track-hwZNL7QVJjE")).toBeInTheDocument();
    unmount();

    const sampleDashboard: HomeDashboardResponse = {
      user_id: "u1",
      cefr_band: "A1",
      timezone: "America/Sao_Paulo",
      gamification: SAMPLE_CATALOG.gamification,
      fsrs_readiness: {
        due_reviews_today: 0,
        procedural_memory_pct: 50,
        declarative_units_count: 1,
        procedural_units_count: 1,
        estimated_review_seconds: 0,
        calibration_mode: "normal",
      },
      curated_topics: [],
      due_warmup_count: 0,
      active_error_nodes_count: 0,
      procedural_units_count: 1,
      declarative_units_count: 1,
      procedural_migration_rate: 50,
      recommended_duration_minutes: 15,
      recommended_mode: "daily_learning",
      recommended_track: "curated_topics",
      recommended_modality: "speaking",
      today_curated_topic_preview: "Daily routine",
      cognitive_profile: "tab_support",
      available_durations: [5, 10, 15, 20, 30],
    };

    render(
      <QuickSetupView
        initialDashboard={sampleDashboard}
        apiClient={createMusicMockClient()}
      />,
    );

    expect(screen.getByTestId("music-nav-link")).toHaveAttribute("href", "/music");
    fireEvent.click(screen.getByTestId("mode-music_immersion"));
    expect(mockPush).toHaveBeenCalledWith("/music");
  });
});
