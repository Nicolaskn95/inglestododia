import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LearnerProfilePanel } from "@/features/learner-profile";
import { createApiClient, type ApiClientPort } from "@/shared/api/client";
import type { LearnerProfileResponse } from "@/shared/api/contracts";
import { formatCefrBandLabel } from "@/shared/lib/cefr-labels";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const BASE_PROFILE: LearnerProfileResponse = {
  cefr_band: "B1",
  motivations: [],
  motivation_prompt_due: true,
  personal_goal: {
    goal_id: "g-1",
    description: "Passar na entrevista",
    target_date: "2026-01-01",
    status: "active",
    created_at: "2025-12-01T00:00:00Z",
    closed_at: null,
  },
  goal_history: [],
  goal_check: {
    reason: "target_date_passed",
    message_pt: "A data que você escolheu passou. Como está esse objetivo?",
  },
  level_change_proposal: {
    proposal_id: "p-1",
    from_level: "B1",
    to_level: "B2",
    direction: "up",
    signal: 0.7,
    evidence_count: 9,
    status: "pending",
    created_at: "2026-01-02T00:00:00Z",
    responded_at: null,
  },
  preferences: { multiple_choice_only: false, adaptations_disabled: false },
  preference_reminder_pt: null,
  explicit_choice_warning: null,
};

function buildClient(overrides: Partial<ApiClientPort>): ApiClientPort {
  return {
    fetchLearnerProfile: vi.fn().mockResolvedValue(BASE_PROFILE),
    answerLevelProposal: vi.fn(),
    answerGoalCheck: vi.fn(),
    skipMotivations: vi.fn(),
    updateMotivations: vi.fn(),
    setPersonalGoal: vi.fn(),
    setLearnerLevel: vi.fn(),
    updateLearnerPreferences: vi.fn(),
    ...overrides,
  } as unknown as ApiClientPort;
}

describe("LearnerProfilePanel — v2 §7.3/§7.4", () => {
  it("level changes only after the learner confirms the proposal", async () => {
    const answerLevelProposal = vi.fn().mockResolvedValue({
      ...BASE_PROFILE,
      cefr_band: "B2",
      level_change_proposal: null,
    });
    render(<LearnerProfilePanel client={buildClient({ answerLevelProposal })} isTabSupport={false} />);

    expect(await screen.findByTestId("level-proposal-card")).toBeInTheDocument();
    expect(answerLevelProposal).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("level-proposal-accept"));
    await waitFor(() => expect(answerLevelProposal).toHaveBeenCalledWith(true));
    await waitFor(() =>
      expect(screen.queryByTestId("level-proposal-card")).not.toBeInTheDocument(),
    );
  });

  it("asks about the goal and lets the learner skip motivations", async () => {
    const skipMotivations = vi.fn().mockResolvedValue({
      ...BASE_PROFILE,
      motivation_prompt_due: false,
    });
    render(<LearnerProfilePanel client={buildClient({ skipMotivations })} isTabSupport={false} />);

    expect(await screen.findByTestId("goal-check-card")).toHaveTextContent("Como está esse objetivo");
    fireEvent.click(screen.getByTestId("motivations-skip"));
    await waitFor(() => expect(skipMotivations).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(screen.queryByTestId("motivations-prompt-card")).not.toBeInTheDocument(),
    );
  });

  it("shows the explicit-choice warning when a preference is turned on", async () => {
    const updateLearnerPreferences = vi.fn().mockResolvedValue({
      ...BASE_PROFILE,
      preferences: { multiple_choice_only: true, adaptations_disabled: false },
      explicit_choice_warning: "Combinado. Só um aviso: escolher entre opções ajuda no começo.",
    });
    render(
      <LearnerProfilePanel client={buildClient({ updateLearnerPreferences })} isTabSupport />,
    );

    fireEvent.click(await screen.findByTestId("pref-multiple-choice-only"));
    await waitFor(() =>
      expect(updateLearnerPreferences).toHaveBeenCalledWith({ multiple_choice_only: true }),
    );
    expect(await screen.findByTestId("preference-note")).toHaveTextContent("Só um aviso");
    expect(screen.getByTestId("pref-adaptations-disabled")).toBeInTheDocument();
  });
});

describe("Learner profile HTTP client and pre_A1 label", () => {
  it("calls the profile endpoints with the expected methods", async () => {
    const fetcher = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify(BASE_PROFILE), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    const client = createApiClient({ baseUrl: "http://127.0.0.1:8000", fetcher });

    await client.answerLevelProposal(false);
    await client.setLearnerLevel("pre_A1");
    await client.updateLearnerPreferences({ adaptations_disabled: true });
    await client.answerSpeechNudge(false);

    const calls = fetcher.mock.calls.map(([url, init]) => [
      String(url),
      (init as RequestInit).method,
      (init as RequestInit).body,
    ]);
    expect(calls).toEqual([
      ["http://127.0.0.1:8000/api/v1/profile/level-proposal", "POST", '{"accept":false}'],
      ["http://127.0.0.1:8000/api/v1/profile/level", "PUT", '{"cefr_band":"pre_A1"}'],
      [
        "http://127.0.0.1:8000/api/v1/profile/preferences",
        "PATCH",
        '{"adaptations_disabled":true}',
      ],
      ["http://127.0.0.1:8000/api/v1/profile/speech-nudge", "POST", '{"accepted":false}'],
    ]);
  });

  it("labels the absolute-beginner level", () => {
    expect(formatCefrBandLabel("pre_A1")).toBe("Pré-A1");
    expect(formatCefrBandLabel("B2")).toBe("B2");
  });
});
