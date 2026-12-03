import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import {
  calculateTimeAllocation,
  validateSessionSetup,
} from "@/features/daily-session/setup-rules";
import { WritingEditorSurface } from "@/features/writing-editor/WritingEditorSurface";
import {
  DURATION_OPTIONS,
  isStage1PromptResponse,
  type CreateSessionRequest,
  type DurationMinutes,
  type FeedbackTurnResponse,
  type NoticingAnnotationBatch,
  type NoticingSpan,
  type Stage1PromptResponse,
  type Stage2RecastResponse,
} from "@/shared/api/contracts";

afterEach(() => {
  cleanup();
});

describe("Frontend Pedagogy Guardrails — Time Allocation (20/60/20)", () => {
  it.each<[DurationMinutes, number, number, number, number]>([
    [10, 120, 360, 120, 2],
    [15, 180, 540, 180, 3],
    [20, 240, 720, 240, 4],
    [30, 360, 1080, 360, 5],
  ])(
    "splits %i min strictly into 20%%/60%%/20%% (%is / %is / %is) with warmup cap %i",
    (duration, expectedWarmup, expectedProduction, expectedFeedback, expectedCap) => {
      const allocation = calculateTimeAllocation(duration);

      expect(allocation.duration_minutes).toBe(duration);
      expect(allocation.total_seconds).toBe(duration * 60);
      expect(allocation.warmup_seconds).toBe(expectedWarmup);
      expect(allocation.production_seconds).toBe(expectedProduction);
      expect(allocation.feedback_seconds).toBe(expectedFeedback);
      expect(
        allocation.warmup_seconds +
          allocation.production_seconds +
          allocation.feedback_seconds,
      ).toBe(duration * 60);

      expect(allocation.warmup_pct).toBe(20);
      expect(allocation.production_pct).toBe(60);
      expect(allocation.feedback_pct).toBe(20);
      expect(allocation.warmup_item_cap).toBe(expectedCap);
      expect(allocation.warmup_item_cap).toBeGreaterThanOrEqual(2);
      expect(allocation.warmup_item_cap).toBeLessThanOrEqual(5);
    },
  );

  it("exposes exactly the four canonical session durations (10, 15, 20, 30)", () => {
    expect(DURATION_OPTIONS).toEqual([10, 15, 20, 30]);
  });
});

describe("Frontend Pedagogy Guardrails — Session Setup Validation", () => {
  it("accepts all four valid mode x track combinations", () => {
    const validPayloads: readonly CreateSessionRequest[] = [
      {
        duration_minutes: 15,
        session_mode: "interview_prep",
        session_track: "hr_interview",
        modality: "speaking",
      },
      {
        duration_minutes: 20,
        session_mode: "interview_prep",
        session_track: "tech_interview",
        modality: "speaking",
      },
      {
        duration_minutes: 10,
        session_mode: "daily_learning",
        session_track: "curated_topics",
        modality: "writing",
      },
      {
        duration_minutes: 30,
        session_mode: "daily_learning",
        session_track: "free_topic",
        modality: "writing",
        custom_topic: "Distributed consensus algorithms",
      },
    ];

    for (const payload of validPayloads) {
      expect(validateSessionSetup(payload)).toEqual({ valid: true });
    }
  });

  it("rejects free_topic when custom_topic is missing, whitespace-only, or under 3 chars", () => {
    const invalidTopics: ReadonlyArray<string | null | undefined> = [
      undefined,
      null,
      "",
      "   ",
      "AI",
      "  go  ",
    ];

    for (const topic of invalidTopics) {
      const result = validateSessionSetup({
        duration_minutes: 15,
        session_mode: "daily_learning",
        session_track: "free_topic",
        modality: "speaking",
        custom_topic: topic,
      });

      expect(result.valid).toBe(false);
      expect(result.error).toBeTruthy();
    }

    const boundaryValid = validateSessionSetup({
      duration_minutes: 15,
      session_mode: "daily_learning",
      session_track: "free_topic",
      modality: "speaking",
      custom_topic: "  SQL  ",
    });
    expect(boundaryValid).toEqual({ valid: true });
  });

  it("rejects incompatible cross mode x track combinations", () => {
    const invalidCrossPairs: ReadonlyArray<CreateSessionRequest> = [
      {
        duration_minutes: 15,
        session_mode: "interview_prep",
        session_track: "free_topic",
        modality: "speaking",
        custom_topic: "System design",
      },
      {
        duration_minutes: 15,
        session_mode: "interview_prep",
        session_track: "curated_topics",
        modality: "speaking",
      },
      {
        duration_minutes: 15,
        session_mode: "daily_learning",
        session_track: "hr_interview",
        modality: "writing",
      },
      {
        duration_minutes: 15,
        session_mode: "daily_learning",
        session_track: "tech_interview",
        modality: "writing",
      },
    ];

    for (const payload of invalidCrossPairs) {
      const result = validateSessionSetup(payload);
      expect(result.valid).toBe(false);
      expect(result.error).toBeTruthy();
    }
  });
});

describe("Frontend Pedagogy Guardrails — WritingEditorSurface (Output Hypothesis)", () => {
  it('renders textarea with spellcheck="false" and autocorrect="off" to expose real memory gaps', () => {
    render(
      <WritingEditorSurface
        promptHint="Explain a critical production incident and how you mitigated it."
        minWords={100}
        maxWords={250}
      />,
    );

    const textarea = screen.getByTestId("writing-editor-textarea");
    expect(textarea).toBeInTheDocument();
    expect(textarea.tagName).toBe("TEXTAREA");
    expect(textarea).toHaveAttribute("spellcheck", "false");
    expect(textarea).toHaveAttribute("autocorrect", "off");
    expect(textarea).toHaveAttribute("autocapitalize", "off");
    expect(textarea).toHaveAttribute("autocomplete", "off");
  });
});

describe("Frontend Pedagogy Guardrails — Noticing & 2-Step Feedback Contracts", () => {
  it("enforces NoticingAnnotationBatch with allow_direct_translation === false and max 15% highlight cap", () => {
    const contractedSpan: NoticingSpan = {
      span_id: "00000000-0000-4000-8000-000000000101",
      unit_id: "00000000-0000-4000-8000-000000000201",
      start_char: 12,
      end_char: 17,
      surface_text: "who'd",
      salience_level: "contracted",
      highlight_style: "underline_dotted_bold",
      structural_tag: "[contraction: who + had/would]",
      contrastive_l2_pair: "who'd -> who had vs. who would",
      requires_noticing_check: true,
    };

    const batch: NoticingAnnotationBatch = {
      allow_direct_translation: false,
      max_highlighted_token_pct: 15,
      spans: [contractedSpan],
    };

    expect(batch.allow_direct_translation).toBe(false);
    expect(batch.max_highlighted_token_pct).toBe(15);
    expect(batch.spans).toHaveLength(1);
    expect(batch.spans[0]?.highlight_style).toBe("underline_dotted_bold");
    expect("translation" in contractedSpan).toBe(false);
    expect("l1_gloss" in contractedSpan).toBe(false);
    expect("portuguese_meaning" in contractedSpan).toBe(false);

    // Compile-time type guard check: direct translation cannot be enabled
    const _forbiddenBatch: NoticingAnnotationBatch = {
      // @ts-expect-error allow_direct_translation must strictly be literal false
      allow_direct_translation: true,
      max_highlighted_token_pct: 15,
      spans: [],
    };
    void _forbiddenBatch;
  });

  it("enforces that Stage1PromptResponse never carries target_correction or contrastive_explanation", () => {
    const stage1Payload: Stage1PromptResponse = {
      stage: "stage_1_prompt",
      error_node_id: "00000000-0000-4000-8000-000000000301",
      feedback_state: "prompted_attempt_1",
      attempt_count: 1,
      original_span: "Yesterday I go",
      error_category: "verb_tense",
      hint_type: "metalinguistic_clue",
      hint_prompt:
        "Check the verb tense in the highlighted span—does it match the exact time frame of the event?",
    };

    const turn: FeedbackTurnResponse = stage1Payload;
    expect(isStage1PromptResponse(turn)).toBe(true);
    expect("target_correction" in stage1Payload).toBe(false);
    expect("contrastive_explanation" in stage1Payload).toBe(false);
    expect(stage1Payload.attempt_count).toBe(1);

    // Compile-time type guard check: Stage 1 forbids target_correction
    const _forbiddenStage1: Stage1PromptResponse = {
      ...stage1Payload,
      // @ts-expect-error target_correction is forbidden on Stage1PromptResponse
      target_correction: "Yesterday I went",
    };
    void _forbiddenStage1;

    // Contrast: Stage 2 recast legitimately unlocks target_correction at attempt_count >= 2
    const stage2Payload: Stage2RecastResponse = {
      stage: "stage_2_recast",
      error_node_id: stage1Payload.error_node_id,
      feedback_state: "recast_shown",
      attempt_count: 2,
      original_span: "Yesterday I go",
      error_category: "verb_tense",
      target_correction: "Yesterday I went",
      contrastive_explanation:
        "Use simple past for a completed event anchored by a finished time marker.",
      requires_original_sentence: true,
    };
    expect(isStage1PromptResponse(stage2Payload)).toBe(false);
    expect(stage2Payload.target_correction).toBe("Yesterday I went");
    expect(stage2Payload.requires_original_sentence).toBe(true);
  });
});
