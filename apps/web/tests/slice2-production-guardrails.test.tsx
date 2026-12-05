import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpeakingStudio } from "@/features/speaking-studio/SpeakingStudio";
import { WritingEditorSurface } from "@/features/writing-editor/WritingEditorSurface";
import { createApiClient, type ApiClientPort } from "@/shared/api/client";
import type {
  GamificationSnapshot,
  NoticingAnnotationBatch,
  NoticingConfirmResponse,
  ProductionScenarioDTO,
  ProductionTurnResponse,
  Stage1PromptResponse,
} from "@/shared/api/contracts";
import { NoticingTextPanel } from "@/shared/ui/NoticingTextPanel";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SAMPLE_SESSION_ID = "00000000-0000-4000-8000-000000000901";
const SAMPLE_SPAN_ID = "00000000-0000-4000-8000-000000000902";
const SAMPLE_UNIT_ID = "00000000-0000-4000-8000-000000000903";
const SAMPLE_ERROR_ID = "00000000-0000-4000-8000-000000000904";

const SAMPLE_GAMIFICATION: GamificationSnapshot = {
  current_streak_days: 4,
  longest_streak_days: 7,
  total_xp: 260,
  daily_xp_today: 40,
  daily_goal_xp: 100,
  completed_today: false,
  last_active_local_date: "2026-12-02",
};

const SAMPLE_NOTICING_TEXT =
  "Teams who'd planned ahead communicate timelines clearly and weigh the trade-offs early.";

const SAMPLE_NOTICING_BATCH: NoticingAnnotationBatch = {
  allow_direct_translation: false,
  max_highlighted_token_pct: 15,
  spans: [
    {
      span_id: SAMPLE_SPAN_ID,
      unit_id: SAMPLE_UNIT_ID,
      start_char: 6,
      end_char: 11,
      surface_text: "who'd",
      salience_level: "contracted",
      highlight_style: "underline_dotted_bold",
      structural_tag: "[contraction: who'd]",
      contrastive_l2_pair: "who'd -> who had vs. who would",
      requires_noticing_check: true,
    },
  ],
};

const SAMPLE_STAGE1_ERROR: Stage1PromptResponse = {
  stage: "stage_1_prompt",
  error_node_id: SAMPLE_ERROR_ID,
  feedback_state: "prompted",
  attempt_count: 1,
  original_span: "Yesterday I go to the deployment review",
  error_category: "verb_tense",
  hint_type: "metalinguistic_clue",
  hint_prompt:
    "Check the verb tense in the highlighted span—does it match the exact past time frame?",
};

const SAMPLE_SCENARIO: ProductionScenarioDTO = {
  scenario_id: "00000000-0000-4000-8000-000000000910",
  topic_category: "technology",
  topic_title: "Distributed Cache Invalidation Trade-offs",
  context_brief: "Explain how your team prevented stale reads during peak load.",
  interviewer_persona: "Staff Software Engineer",
  opening_prompt:
    "Walk me through the architecture trade-offs you evaluated when scaling your cache layer.",
  follow_up_prompts: [
    "Why did you pick that eviction strategy over a simpler TTL?",
  ],
  support_text: SAMPLE_NOTICING_TEXT,
  tts_style: "calm, analytical senior engineer, crisp articulation",
  cefr_target: "B2",
  noticing_annotations: SAMPLE_NOTICING_BATCH,
  calibration_mode: "normal",
  consolidated_count: 17,
  target_count: 3,
  consolidated_ratio_pct: 85,
  target_ratio_pct: 15,
  i_plus_1_target_ratio: 0.15,
  target_structures: [
    {
      unit_id: SAMPLE_UNIT_ID,
      structural_tag: "[present_perfect_since]",
      error_category: "verb_tense",
      salience_level: "salient",
    },
  ],
  word_count_target: null,
  turn_duration_target_sec: { min_sec: 30, max_sec: 90 },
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
    fetchSession: vi.fn(),
    submitWarmupItem: vi.fn(),
    submitProductionTextTurn: vi.fn(),
    submitProductionAudioTurn: vi.fn(),
    synthesizeTts: vi.fn(),
    confirmNoticingSpan: vi.fn(),
    activateSessionNoticing: vi.fn().mockResolvedValue({
      session_id: SAMPLE_SESSION_ID,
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

describe("Slice 2 Frontend Guardrails — WritingEditorSurface", () => {
  it("enforces spellcheck=false, tracks Backspace edit_backtrack_count, submits text turn, and renders L2-only NoticingTextPanel", async () => {
    const writingTurnResponse: ProductionTurnResponse = {
      session_id: SAMPLE_SESSION_ID,
      turn_id: "00000000-0000-4000-8000-000000000920",
      turn_number: 1,
      modality: "writing",
      transcript: SAMPLE_NOTICING_TEXT,
      word_count: 13,
      fluency_metrics: {
        asr_confidence: 1.0,
        hesitation_ratio: 0.0,
        response_latency_ms: 420,
        edit_backtrack_count: 2,
        speech_rate_wpm: null,
        fluency_summary: "Clear written argument with one verb-tense gap for Stage 1 repair.",
      },
      interlocutor_followup:
        "What risk surprised your team most once the rollout went live?",
      noticing_annotations: SAMPLE_NOTICING_BATCH,
      pending_error_nodes: [SAMPLE_STAGE1_ERROR],
      chunks_noticed_count: 1,
      xp_awarded: 20,
      ready_for_feedback_block: true,
      gamification: SAMPLE_GAMIFICATION,
    };

    const submitProductionTextTurn = vi.fn().mockResolvedValue(writingTurnResponse);
    const confirmNoticingSpan = vi.fn().mockResolvedValue({
      span_id: SAMPLE_SPAN_ID,
      unit_id: SAMPLE_UNIT_ID,
      noticed: true,
      confirmed_at: "2026-12-02T12:01:00Z",
      fsrs_eligible: true,
    } satisfies NoticingConfirmResponse);
    const apiClient = createMockApiClient({
      submitProductionTextTurn,
      confirmNoticingSpan,
    });

    render(
      <WritingEditorSurface
        sessionId={SAMPLE_SESSION_ID}
        apiClient={apiClient}
        promptHint="Explain how your team coordinates architectural trade-offs."
        minWords={100}
        maxWords={250}
      />,
    );

    const textarea = screen.getByTestId("writing-editor-textarea");
    expect(textarea).toHaveAttribute("spellcheck", "false");
    expect(textarea).toHaveAttribute("autocorrect", "off");
    expect(textarea).toHaveAttribute("autocapitalize", "off");
    expect(textarea).toHaveAttribute("autocomplete", "off");

    // Simulate two separate typing -> Backspace revision bursts so edit_backtrack_count == 2
    fireEvent.keyDown(textarea, { key: "T" });
    fireEvent.keyDown(textarea, { key: "Backspace" });
    fireEvent.keyDown(textarea, { key: "e" });
    fireEvent.keyDown(textarea, { key: "Backspace" });
    fireEvent.change(textarea, {
      target: {
        value:
          "Yesterday I go to the deployment review with teams who'd planned ahead.",
      },
    });

    const submitButton = screen.getByTestId("writing-submit-button");
    expect(submitButton).toBeEnabled();
    fireEvent.click(submitButton);

    await waitFor(() => {
      expect(submitProductionTextTurn).toHaveBeenCalledTimes(1);
    });

    expect(submitProductionTextTurn).toHaveBeenCalledWith(SAMPLE_SESSION_ID, {
      submission_text:
        "Yesterday I go to the deployment review with teams who'd planned ahead.",
      response_latency_ms: expect.any(Number),
      edit_backtrack_count: 2,
    });

    // NoticingTextPanel renders post-submission in strict L2-only mode (no direct translation)
    const noticingPanel = await screen.findByTestId("noticing-text-panel");
    expect(noticingPanel).toBeInTheDocument();
    expect(noticingPanel).toHaveTextContent(/L2-only/i);
    expect(noticingPanel.textContent).not.toMatch(
      /(em portugu[eê]s|significa|equivale a|tradu[cç][aã]o\s*:|quem tinha)/i,
    );

    // Stage 1 pending hint renders without ever leaking target_correction
    const hintsBox = screen.getByTestId("writing-pending-hints-1");
    expect(hintsBox).toHaveTextContent(SAMPLE_STAGE1_ERROR.hint_prompt);
    expect(hintsBox.textContent).not.toMatch(/Yesterday I went/i);
  });
});

describe("Slice 2 Frontend Guardrails — SpeakingStudio", () => {
  it("renders TTS and record controls, invokes synthesizeTts, and never renders target_correction in pending_error_nodes", async () => {
    const wavBytes = new Uint8Array([82, 73, 70, 70, 36, 0, 0, 0, 87, 65, 86, 69]);
    const synthesizeTts = vi
      .fn()
      .mockResolvedValue(new Blob([wavBytes], { type: "audio/wav" }));

    // Even if a rogue runtime object smuggled target_correction, UI must NEVER render it
    const rogueStage1Node = {
      ...SAMPLE_STAGE1_ERROR,
      target_correction: "FORBIDDEN_SECRET_RECAST_WENT",
    } as unknown as Stage1PromptResponse;

    const speakingTurnResponse: ProductionTurnResponse = {
      session_id: SAMPLE_SESSION_ID,
      turn_id: "00000000-0000-4000-8000-000000000930",
      turn_number: 1,
      modality: "speaking",
      transcript:
        "Yesterday I go to the deployment review and weighed cache trade-offs carefully.",
      word_count: 12,
      fluency_metrics: {
        asr_confidence: 0.94,
        hesitation_ratio: 0.08,
        response_latency_ms: 1100,
        edit_backtrack_count: 0,
        speech_rate_wpm: 134,
        fluency_summary: "Steady speaking cadence with one past-tense gap.",
      },
      interlocutor_followup:
        "How would your cache invalidation strategy hold up under a sudden region failover?",
      noticing_annotations: {
        allow_direct_translation: false,
        max_highlighted_token_pct: 15,
        spans: [],
      },
      pending_error_nodes: [rogueStage1Node],
      chunks_noticed_count: 1,
      xp_awarded: 20,
      ready_for_feedback_block: true,
      gamification: SAMPLE_GAMIFICATION,
    };

    const submitProductionAudioTurn = vi.fn().mockResolvedValue(speakingTurnResponse);
    const apiClient = createMockApiClient({
      synthesizeTts,
      submitProductionAudioTurn,
    });

    render(
      <SpeakingStudio
        sessionId={SAMPLE_SESSION_ID}
        scenario={SAMPLE_SCENARIO}
        sessionTrack="tech_interview"
        apiClient={apiClient}
      />,
    );

    const ttsPlayButton = screen.getByTestId("tts-play-button");
    const ttsMuteButton = screen.getByTestId("tts-mute-button");
    const recordButton = screen.getByTestId("record-audio-button");

    expect(ttsPlayButton).toBeInTheDocument();
    expect(ttsMuteButton).toBeInTheDocument();
    expect(recordButton).toBeInTheDocument();

    // Trigger TTS playback -> calls apiClient.synthesizeTts with mapped tech_interviewer persona
    fireEvent.click(ttsPlayButton);
    await waitFor(() => {
      expect(synthesizeTts).toHaveBeenCalledTimes(1);
    });
    expect(synthesizeTts).toHaveBeenCalledWith(SAMPLE_SESSION_ID, {
      text: SAMPLE_SCENARIO.opening_prompt,
      persona: "tech_interviewer",
    });

    // Verify mute toggle updates aria-pressed
    expect(ttsMuteButton).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(ttsMuteButton);
    expect(ttsMuteButton).toHaveAttribute("aria-pressed", "true");

    // In jsdom MediaRecorder is absent -> clicking record activates safe audio file fallback
    fireEvent.click(recordButton);
    const fileInput = await screen.findByLabelText(/Selecionar arquivo de áudio/i);
    const syntheticWebm = new File([new Uint8Array([0x1a, 0x45, 0xdf, 0xa3])], "turn.webm", {
      type: "audio/webm",
    });
    fireEvent.change(fileInput, { target: { files: [syntheticWebm] } });

    const submitAudioButton = await screen.findByTestId("submit-audio-turn-button");
    fireEvent.click(submitAudioButton);

    const pendingHintsCard = await screen.findByTestId("turn-pending-hints-1");
    expect(submitProductionAudioTurn).toHaveBeenCalledTimes(1);
    expect(pendingHintsCard).toHaveTextContent(SAMPLE_STAGE1_ERROR.hint_prompt);

    // Guardrail: neither target_correction key nor leaked value may ever be rendered
    expect(pendingHintsCard.textContent).not.toContain("FORBIDDEN_SECRET_RECAST_WENT");
    expect(pendingHintsCard.textContent).not.toContain("target_correction");
    expect(screen.queryByText(/FORBIDDEN_SECRET_RECAST_WENT/)).not.toBeInTheDocument();
  });
});

describe("Slice 2 Frontend Guardrails — NoticingTextPanel", () => {
  it("displays structural_tag without Portuguese translation and invokes onConfirmSpan on confirmation", async () => {
    const confirmResponse: NoticingConfirmResponse = {
      span_id: SAMPLE_SPAN_ID,
      unit_id: SAMPLE_UNIT_ID,
      noticed: true,
      confirmed_at: "2026-12-02T12:01:00Z",
      fsrs_eligible: true,
    };
    const onConfirmSpan = vi.fn().mockResolvedValue(confirmResponse);

    render(
      <NoticingTextPanel
        text={SAMPLE_NOTICING_TEXT}
        batch={SAMPLE_NOTICING_BATCH}
        onConfirmSpan={onConfirmSpan}
      />,
    );

    const spanButton = screen.getByTestId(`noticing-span-${SAMPLE_SPAN_ID}`);
    expect(spanButton).toHaveAttribute("data-highlight-style", "underline_dotted_bold");
    expect(spanButton).toHaveAttribute("data-salience-level", "contracted");

    // Inspect highlighted structural span
    fireEvent.click(spanButton);

    const detailCard = await screen.findByTestId("noticing-detail-card");
    const structuralTag = screen.getByTestId("noticing-structural-tag");
    expect(structuralTag).toHaveTextContent("[contraction: who'd]");
    expect(screen.getByTestId("noticing-contrastive-pair")).toHaveTextContent(
      "who'd -> who had vs. who would",
    );

    // Zero direct Portuguese gloss or translation inside the noticing detail card
    expect(detailCard.textContent).not.toMatch(
      /(em portugu[eê]s|significa|equivale a|tradu[cç][aã]o\s*:|quem tinha|quem teria)/i,
    );

    // Submit L2 noticing confirmation response
    const confirmInput = screen.getByTestId("noticing-confirm-input");
    expect(confirmInput).toHaveAttribute("spellcheck", "false");
    fireEvent.change(confirmInput, {
      target: { value: "who'd expands to who had before a past participle." },
    });

    const confirmButton = screen.getByTestId("noticing-confirm-button");
    expect(confirmButton).toBeEnabled();
    fireEvent.click(confirmButton);

    await waitFor(() => {
      expect(onConfirmSpan).toHaveBeenCalledTimes(1);
    });
    expect(onConfirmSpan).toHaveBeenCalledWith(
      SAMPLE_SPAN_ID,
      "who'd expands to who had before a past participle.",
    );

    const confirmedBadge = await screen.findByTestId("noticing-confirmed-badge");
    expect(confirmedBadge).toHaveTextContent(/Notado · FSRS ativo/i);
  });
});

describe("SpeakingStudio — Microphone Device Selection & Speech Quality Constraints", () => {
  it("lists audioinput devices, applies selected exact deviceId & 128kbps bitrate, and offers Gravar de novo", async () => {
    const origMediaDevices = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
    const origMediaRecorder = globalThis.MediaRecorder;
    const origCreateObjectUrl = URL.createObjectURL;

    const fakeStopTrack = vi.fn();
    const fakeStream = {
      getTracks: () => [{ stop: fakeStopTrack }],
      getAudioTracks: () => [
        {
          label: "Microfone (5- Logitech USB Headset) (046d:0a8f)",
          getSettings: () => ({ deviceId: "logitech-usb-id" }),
        },
      ],
    } as unknown as MediaStream;

    const getUserMedia = vi.fn().mockResolvedValue(fakeStream);
    const enumerateDevices = vi.fn().mockResolvedValue([
      {
        deviceId: "intel-array-id",
        kind: "audioinput",
        label: "Grupo de microfones (2- Tecnologia Intel® Smart Sound)",
      },
      {
        deviceId: "logitech-usb-id",
        kind: "audioinput",
        label: "Microfone (5- Logitech USB Headset) (046d:0a8f)",
      },
    ]);

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        enumerateDevices,
        getUserMedia,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      },
    });
    URL.createObjectURL = vi.fn().mockReturnValue("blob:http://localhost:3000/fake-audio");

    const recorderInstances: Array<{
      options?: MediaRecorderOptions;
      state: RecordingState;
      ondataavailable: ((evt: BlobEvent) => void) | null;
      onstop: (() => void) | null;
      start: () => void;
      stop: () => void;
    }> = [];

    class FakeMediaRecorder {
      static isTypeSupported = (mime: string) => mime === "audio/webm;codecs=opus";
      state: RecordingState = "inactive";
      ondataavailable: ((evt: BlobEvent) => void) | null = null;
      onstop: (() => void) | null = null;
      onerror: (() => void) | null = null;
      options?: MediaRecorderOptions;

      constructor(_stream: MediaStream, options?: MediaRecorderOptions) {
        this.options = options;
        recorderInstances.push(this);
      }

      start() {
        this.state = "recording";
      }

      stop() {
        this.state = "inactive";
        this.ondataavailable?.({
          data: new Blob([new Uint8Array([1, 2, 3, 4])], { type: "audio/webm" }),
        } as BlobEvent);
        this.onstop?.();
      }
    }

    globalThis.MediaRecorder = FakeMediaRecorder as unknown as typeof MediaRecorder;

    try {
      window.localStorage.removeItem("ecs.preferred_mic_device_id");
      render(
        <SpeakingStudio
          sessionId={SAMPLE_SESSION_ID}
          scenario={SAMPLE_SCENARIO}
          sessionTrack="tech_interview"
          apiClient={createMockApiClient()}
        />,
      );

      const micSelect = (await screen.findByTestId("mic-device-select")) as HTMLSelectElement;
      await waitFor(() => {
        expect(micSelect.options).toHaveLength(2);
      });

      fireEvent.change(micSelect, { target: { value: "logitech-usb-id" } });
      expect(micSelect.value).toBe("logitech-usb-id");

      fireEvent.click(screen.getByTestId("record-audio-button"));

      await waitFor(() => {
        expect(getUserMedia).toHaveBeenCalledTimes(1);
      });
      expect(getUserMedia).toHaveBeenCalledWith({
        audio: {
          deviceId: { exact: "logitech-usb-id" },
          channelCount: { ideal: 1 },
          sampleRate: { ideal: 48000 },
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      expect(recorderInstances[0]?.options).toEqual({
        mimeType: "audio/webm;codecs=opus",
        audioBitsPerSecond: 128000,
      });

      // Stop recording -> renders "Gravar de novo" + mic selector + <audio> preview
      fireEvent.click(screen.getByTestId("record-audio-button"));
      expect(await screen.findByTestId("re-record-audio-button")).toHaveTextContent("Gravar de novo");
      expect(screen.getByTestId("recorded-audio-preview")).toBeInTheDocument();
      expect(screen.getByTestId("active-mic-label")).toHaveTextContent(
        "Microfone (5- Logitech USB Headset) (046d:0a8f)",
      );
      expect(screen.getByTestId("mic-device-select")).toBeInTheDocument();
    } finally {
      window.localStorage.removeItem("ecs.preferred_mic_device_id");
      if (origMediaDevices) {
        Object.defineProperty(navigator, "mediaDevices", origMediaDevices);
      } else {
        Object.defineProperty(navigator, "mediaDevices", {
          configurable: true,
          value: undefined,
        });
      }
      globalThis.MediaRecorder = origMediaRecorder;
      URL.createObjectURL = origCreateObjectUrl;
    }
  });
});

describe("Slice 2 Frontend Guardrails — Synchronized Noticing Window & Error Extraction", () => {
  it("locks Noticing submission when server remaining window is 0 and parses structured backend errors", async () => {
    const onActivateSpans = vi.fn().mockResolvedValue({ [SAMPLE_SPAN_ID]: 0 });

    render(
      <NoticingTextPanel
        text={SAMPLE_NOTICING_TEXT}
        batch={SAMPLE_NOTICING_BATCH}
        onConfirmSpan={vi.fn()}
        onActivateSpans={onActivateSpans}
      />,
    );

    await waitFor(() => {
      expect(onActivateSpans).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByTestId("noticing-window-badge")).toHaveTextContent("Janela 120s encerrada");

    fireEvent.click(screen.getByTestId(`noticing-span-${SAMPLE_SPAN_ID}`));
    const confirmInput = await screen.findByTestId("noticing-confirm-input");
    expect(confirmInput).toBeDisabled();
    expect(screen.getByTestId("noticing-confirm-button")).toBeDisabled();
    expect(screen.getByTestId("noticing-window-expired-hint")).toHaveTextContent(/120s/);

    // Verify extractFastApiError extracts structured { error: { code, message } }
    const expiredResponse = new Response(
      JSON.stringify({
        error: {
          code: "NOTICING_WINDOW_EXPIRED",
          message: "Noticing confirmation window (120s) has expired.",
        },
      }),
      { status: 422, headers: { "content-type": "application/json" } },
    );
    const client = createApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetcher: vi.fn().mockResolvedValue(expiredResponse),
    });

    await expect(
      client.confirmNoticingSpan(SAMPLE_SPAN_ID, { user_response: "responsible for planning" }),
    ).rejects.toThrow(/120s/);
  });
});
