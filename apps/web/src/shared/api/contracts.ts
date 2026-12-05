/**
 * End-to-end typed contracts aligned 1:1 with `services/cognitive-engine`
 * and `docs/pedagogy-engine.md` / `docs/PRD.md`.
 */

export type DurationMinutes = 5 | 10 | 15 | 20 | 30;

/** v2 (model p11): the duration is only an estimate and 5 min is available to everyone. */
export const DURATION_OPTIONS: readonly DurationMinutes[] = [5, 10, 15, 20, 30] as const;

export const TAB_DURATION_OPTIONS: readonly DurationMinutes[] = [5, 10, 15, 20, 30] as const;

export type CognitiveProfile = "standard" | "tab_support";

export type EnergyMoodState = "low_energy" | "stable" | "accelerated";

export interface UpdatePreferencesRequest {
  readonly cognitive_profile: CognitiveProfile;
}

export interface TabSemanticClusterDTO {
  readonly category_label: string;
  readonly items: readonly string[];
}

export interface TabSessionAdaptationDTO {
  readonly enabled: boolean;
  readonly energy_mood_state: EnergyMoodState;
  readonly single_category_focus?: string | null;
  readonly sentence_starters: readonly string[];
  readonly semantic_clusters: readonly TabSemanticClusterDTO[];
  /** v2: low-energy days keep the hint first, only lighter (no direct answer). */
  readonly gentle_hint_support: boolean;
  readonly hide_countdown_timer: boolean;
  readonly enable_mindfulness_anchor: boolean;
  readonly single_channel_recommended: boolean;
  readonly break_checkpoint_after_sec?: number | null;
  readonly pacing_guard_active: boolean;
  readonly max_new_units_today: number;
  readonly compassionate_streak_grace_days: number;
  readonly guidance_message_pt: string;
  readonly cefr_band?: CefrBand;
  readonly show_l1_gloss?: boolean;
  readonly item_hints?: Readonly<Record<string, string>>;
}

export type SessionMode = "interview_prep" | "daily_learning";

/** v2 (model p11, p22): Free Session (no clock) or learner-defined Pressure Rehearsal. */
export type SessionType = "free" | "pressure_rehearsal";

export interface RehearsalSpec {
  readonly context: string;
  readonly role: string;
  readonly interview_type?: string;
  readonly working_language?: string;
}

export type InterviewTrack = "hr_interview" | "tech_interview";

export type DailyLearningTrack = "curated_topics" | "free_topic";

export type SessionTrack = InterviewTrack | DailyLearningTrack;

export type Modality = "speaking" | "writing";

export type SessionBlockId = "warmup" | "production" | "feedback";

export type SessionStatus =
  | "bootstrapped"
  | "in_progress"
  | "completed"
  | "abandoned";

/** v2 (p7, p25): the scale starts at the absolute beginner (pre_A1). */
export type CefrBand = "pre_A1" | "A1" | "A2" | "B1" | "B2" | "C1" | "C2";

export type CalibrationMode = "normal" | "downshift";

export type LearningUnitType = "error_node" | "active_chunk";

export type MemoryStage = "declarative" | "procedural";

export type FsrsRating = 1 | 2 | 3 | 4;

export type FeedbackState =
  | "detected"
  | "prompted"
  | "recast_shown"
  | "reformulation_verified"
  | "resolved";

export type AllowedHintType =
  | "metalinguistic_clue"
  | "clarification_request"
  | "elicitation";

export type ErrorCategory =
  | "verb_tense"
  | "preposition"
  | "lexical_collocation"
  | "syntax_order"
  | "subject_verb_agreement"
  | "article_determiner"
  | "conditional_modality"
  | "morphological_inflection"
  | "pronunciation_intelligibility";

export type SalienceLevel = "bound" | "contracted" | "homophonous" | "salient";

export type HighlightStyle =
  | "underline_dotted_bold"
  | "pill_outline_structural"
  | "highlight_amber_gap";

export type CuratedTopicCategory =
  | "everyday_life"
  | "current_affairs"
  | "technology"
  | "opinion_debates"
  | "real_world_scenarios";

export interface TimeAllocation {
  readonly duration_minutes: DurationMinutes;
  readonly total_seconds: number;
  readonly warmup_seconds: number;
  readonly production_seconds: number;
  readonly feedback_seconds: number;
  readonly warmup_pct: 20;
  readonly production_pct: 60;
  readonly feedback_pct: 20;
  readonly warmup_item_cap: number;
}

export interface CreateSessionRequest {
  readonly duration_minutes: DurationMinutes;
  readonly session_mode: SessionMode;
  readonly session_track: SessionTrack;
  readonly modality: Modality;
  readonly custom_topic?: string | null;
  readonly selected_curated_topic_id?: string | null;
  readonly energy_mood_state?: EnergyMoodState | null;
  readonly session_type?: SessionType;
  readonly rehearsal_spec?: RehearsalSpec | null;
  readonly explicit_intensity_choice?: boolean;
  /** v2 (p12): more new content than today's default (after an absence, calm days). */
  readonly explicit_more_new_units?: boolean;
}

export interface GamificationSnapshot {
  readonly current_streak_days: number;
  readonly longest_streak_days: number;
  readonly total_xp: number;
  readonly daily_xp_today: number;
  readonly daily_goal_xp: number;
  readonly completed_today: boolean;
  readonly last_active_local_date?: string | null;
  readonly streak_protected_by_grace?: boolean;
  /** v2 (p6): days with any practice; never decreases. */
  readonly total_practice_days?: number;
  /** v2 (p6): true after the absence margin — show total days instead of the streak. */
  readonly highlight_total_days?: boolean;
}

export interface FsrsReadinessSnapshot {
  readonly due_reviews_today: number;
  readonly procedural_memory_pct: number;
  readonly declarative_units_count: number;
  readonly procedural_units_count: number;
  readonly estimated_review_seconds: number;
  readonly calibration_mode: CalibrationMode;
}

export interface CuratedTopicSuggestion {
  readonly topic_id: string;
  readonly title: string;
  readonly category: CuratedTopicCategory;
  readonly summary: string;
  readonly cefr_band: CefrBand;
  readonly matched_due_targets: number;
}

export interface HomeDashboardResponse {
  readonly user_id: string;
  readonly cefr_band: CefrBand;
  readonly timezone: string;
  readonly gamification: GamificationSnapshot;
  readonly fsrs_readiness: FsrsReadinessSnapshot;
  readonly curated_topics: readonly CuratedTopicSuggestion[];
  readonly due_warmup_count: number;
  readonly active_error_nodes_count: number;
  readonly procedural_units_count: number;
  readonly declarative_units_count: number;
  readonly procedural_migration_rate: number;
  readonly recommended_duration_minutes: DurationMinutes;
  readonly recommended_mode: SessionMode;
  readonly recommended_track: SessionTrack;
  readonly recommended_modality: Modality;
  readonly today_curated_topic_preview: string;
  readonly available_durations: readonly DurationMinutes[];
  readonly cognitive_profile?: CognitiveProfile;
  readonly tab_adaptations?: TabSessionAdaptationDTO | null;
}

export type WarmupChallengeKind =
  | "active_reformulation"
  | "context_completion"
  | "spontaneous_anchor";

export interface WarmupItemDTO {
  readonly unit_id: string;
  readonly unit_type: LearningUnitType;
  readonly challenge_kind: WarmupChallengeKind;
  readonly category_label: string;
  readonly prompt_instruction: string;
  readonly context_cue: string;
  readonly structural_tag: string;
  readonly days_since_last_seen: number;
  readonly original_span: string;
  readonly error_category: ErrorCategory | null;
  readonly retrievability: number;
  readonly due_at: string;
  readonly stability_days: number;
  readonly memory_stage: MemoryStage;
  /** Compile-time guardrail: active recall never reveals the target correction upfront. */
  readonly target_correction?: never;
  /** Compile-time guardrail: multiple-choice options are forbidden by SLA pedagogy. */
  readonly options?: never;
  /** Compile-time guardrail: passive L1 translation flashcards are forbidden. */
  readonly direct_translation?: never;
}

export interface NoticingSpan {
  readonly span_id: string;
  readonly unit_id?: string | null;
  readonly start_char: number;
  readonly end_char: number;
  readonly surface_text: string;
  readonly salience_level: SalienceLevel;
  readonly highlight_style: HighlightStyle;
  readonly structural_tag: string;
  readonly contrastive_l2_pair?: string | null;
  readonly requires_noticing_check: boolean;
  /** Compile-time guardrail: zero direct L1 translation in Noticing spans. */
  readonly translation?: never;
  readonly l1_gloss?: never;
  readonly portuguese_meaning?: never;
}

export interface NoticingAnnotationBatch {
  readonly allow_direct_translation: false;
  readonly max_highlighted_token_pct: 15;
  readonly spans: readonly NoticingSpan[];
}

export interface TargetStructureCue {
  readonly unit_id: string;
  readonly structural_tag: string;
  readonly error_category: ErrorCategory | null;
  readonly salience_level: SalienceLevel;
}

export interface WordCountTarget {
  readonly min_words: number;
  readonly max_words: number;
}

export interface TurnDurationTargetSec {
  readonly min_sec: number;
  readonly max_sec: number;
}

export interface ProductionScenarioDTO {
  readonly scenario_id: string;
  readonly topic_category: string;
  readonly topic_title: string;
  readonly context_brief: string;
  readonly interviewer_persona: string;
  readonly opening_prompt: string;
  readonly follow_up_prompts: readonly string[];
  readonly support_text: string;
  readonly tts_style: string;
  readonly cefr_target: CefrBand;
  readonly noticing_annotations: NoticingAnnotationBatch;
  readonly calibration_mode: CalibrationMode;
  readonly consolidated_count: number;
  readonly target_count: number;
  readonly consolidated_ratio_pct: 85 | 90;
  readonly target_ratio_pct: 15 | 10;
  readonly i_plus_1_target_ratio: number;
  readonly target_structures: readonly TargetStructureCue[];
  readonly word_count_target?: WordCountTarget | null;
  readonly turn_duration_target_sec?: TurnDurationTargetSec | null;
}

export interface SessionBootstrapResponse {
  readonly session_id: string;
  readonly user_id: string;
  readonly status: SessionStatus;
  readonly active_block: SessionBlockId;
  readonly xp_reward_estimate: number;
  readonly created_at: string;
  readonly session_mode: SessionMode;
  readonly session_track: SessionTrack;
  readonly modality: Modality;
  readonly custom_topic?: string | null;
  readonly time_allocation: TimeAllocation;
  readonly gamification: GamificationSnapshot;
  readonly warmup_items: readonly WarmupItemDTO[];
  readonly completed_warmup_ids?: readonly string[];
  readonly production_scenario: ProductionScenarioDTO;
  readonly watchlist_error_ids: readonly string[];
  readonly pending_error_nodes?: readonly FeedbackTurnResponse[];
  readonly cognitive_profile?: CognitiveProfile;
  readonly energy_mood_state?: EnergyMoodState;
  readonly tab_adaptations?: TabSessionAdaptationDTO | null;
  readonly session_type?: SessionType;
  readonly rehearsal_spec?: RehearsalSpec | null;
  /** v2 (p12): short warning when an explicit choice overrides an evidence default. */
  readonly explicit_choice_warning?: string | null;
  /** v2 (p5, p13): one short speaking invitation, or a reconnection message. */
  readonly speech_nudge?: SpeechNudgeDTO | null;
  /** v2 (p6): first session after an absence beyond the margin is consolidation only. */
  readonly returning_after_absence?: boolean;
  readonly welcome_back_message_pt?: string | null;
}

/**
 * Hint-first Corrective Feedback Contracts (Lyster & Saito + Swain), v2 graduated hints.
 * Compile-time lock prevents `target_correction` from existing on Stage 1 payloads.
 */
export interface Stage1PromptResponse {
  readonly stage: "stage_1_prompt";
  readonly error_node_id: string;
  readonly feedback_state: "prompted";
  readonly attempt_count: 1;
  /** v2: current hint round (1..max_hint_rounds), each more explicit. */
  readonly hint_round?: number;
  readonly max_hint_rounds?: number;
  readonly original_span: string;
  readonly error_category: ErrorCategory;
  readonly hint_type: AllowedHintType;
  readonly hint_prompt: string;
  readonly feedback_note?: string | null;
  readonly supportive_note_pt?: string | null;
  readonly word_bank_cues?: readonly string[];
  /** Compile-time lock: target_correction is strictly forbidden during Stage 1. */
  readonly target_correction?: never;
  /** Compile-time lock: contrastive_explanation is strictly forbidden during Stage 1. */
  readonly contrastive_explanation?: never;
}

export interface Stage2RecastResponse {
  readonly stage: "stage_2_recast";
  readonly error_node_id: string;
  readonly feedback_state: "recast_shown";
  readonly attempt_count: number;
  readonly original_span: string;
  readonly error_category: ErrorCategory;
  readonly target_correction: string;
  readonly contrastive_explanation: string;
  readonly requires_original_sentence: true;
  readonly feedback_note?: string | null;
  readonly supportive_note_pt?: string | null;
  readonly word_bank_cues?: readonly string[];
  /** v2 (p12): present when the learner explicitly asked to see the answer. */
  readonly explicit_choice_warning?: string | null;
}

/** v2 (p12, p16): explicit request to see the answer; the warning must have been shown. */
export interface ExplicitRevealRequest {
  readonly acknowledged_warning: true;
}

export interface ReformulationVerifiedResponse {
  readonly stage: "verified";
  readonly error_node_id: string;
  readonly feedback_state: "reformulation_verified";
  readonly attempt_count: number;
  readonly self_repaired: boolean;
  readonly fsrs_rating_applied: 1 | 2;
}

export type FeedbackTurnResponse =
  | Stage1PromptResponse
  | Stage2RecastResponse
  | ReformulationVerifiedResponse;

export function isStage1PromptResponse(
  turn: FeedbackTurnResponse,
): turn is Stage1PromptResponse {
  return turn.stage === "stage_1_prompt";
}

export function isStage2RecastResponse(
  turn: FeedbackTurnResponse,
): turn is Stage2RecastResponse {
  return turn.stage === "stage_2_recast";
}

export function isReformulationVerifiedResponse(
  turn: FeedbackTurnResponse,
): turn is ReformulationVerifiedResponse {
  return turn.stage === "verified";
}

/**
 * Slice 2 — Active Recall Warmup, Multimodal Production (Audio/Text), TTS, and Schmidt Noticing.
 */
export interface WarmupSubmitRequest {
  readonly submission_text: string;
  readonly modality: Modality;
  readonly response_latency_ms: number;
  readonly hesitation_ratio: number;
  readonly edit_backtrack_count: number;
  readonly hint_used: boolean;
}

export interface WarmupEvaluationResponse {
  readonly session_id: string;
  readonly unit_id: string;
  readonly is_correct: boolean;
  readonly fsrs_rating_applied: 1 | 2 | 3 | null;
  readonly is_canonical_daily_review: boolean | null;
  readonly new_stability_days: number | null;
  readonly new_memory_stage: MemoryStage | null;
  readonly xp_awarded: number;
  readonly feedback_turn: Stage1PromptResponse | null;
  readonly warmup_completed_count: number;
  readonly warmup_total_count: number;
  readonly block_completed: boolean;
  readonly next_block: SessionBlockId;
  readonly gamification: GamificationSnapshot;
}

export interface ProductionTurnTextRequest {
  readonly submission_text: string;
  readonly response_latency_ms: number;
  readonly edit_backtrack_count: number;
}

export interface FluencyMetricsDTO {
  readonly asr_confidence: number;
  readonly hesitation_ratio: number;
  readonly response_latency_ms: number;
  readonly edit_backtrack_count: number;
  readonly speech_rate_wpm: number | null;
  readonly fluency_summary: string;
}

export interface ProductionTurnResponse {
  readonly session_id: string;
  readonly turn_id: string;
  readonly turn_number: number;
  readonly modality: Modality;
  readonly transcript: string;
  readonly word_count: number;
  readonly fluency_metrics: FluencyMetricsDTO;
  readonly interlocutor_followup: string;
  readonly noticing_annotations: NoticingAnnotationBatch;
  readonly pending_error_nodes: readonly Stage1PromptResponse[];
  readonly chunks_noticed_count: number;
  readonly xp_awarded: number;
  readonly ready_for_feedback_block: boolean;
  readonly gamification: GamificationSnapshot;
}

export type TtsPersona = "hr_recruiter" | "tech_interviewer" | "daily_partner";

export interface TtsSynthesizeRequest {
  readonly text: string;
  readonly persona: TtsPersona;
}

export interface NoticingConfirmRequest {
  readonly user_response: string;
}

export interface NoticingConfirmResponse {
  readonly span_id: string;
  readonly unit_id: string | null;
  readonly noticed: true;
  readonly confirmed_at: string;
  readonly fsrs_eligible: boolean;
}

export interface NoticingActivateResponse {
  readonly session_id: string;
  readonly remaining_seconds_by_span: Readonly<Record<string, number>>;
}

/**
 * Slice 3 — 2-Step Corrective Feedback Attempt, Atomic Session Completion, and Daily Diagnostic Summary.
 */
export interface SubmitFeedbackAttemptRequest {
  readonly submission: string;
  readonly modality: Modality;
  readonly response_latency_ms: number;
  readonly hesitation_ratio: number;
  readonly edit_backtrack_count: number;
}

export interface CompleteSessionRequest {
  readonly force_early_exit?: boolean;
}

export interface MigratedUnitDTO {
  readonly unit_id: string;
  readonly unit_type: LearningUnitType;
  readonly canonical_text: string;
  readonly stability_days: number;
  readonly lapses: number;
}

export type ImprovementDimension = "grammar" | "collocation" | "fluency_hesitation";

export interface ImprovementPointDTO {
  readonly dimension: ImprovementDimension;
  readonly title: string;
  readonly detail: string;
  readonly example_span?: string | null;
  readonly target_form?: string | null;
}

export interface TomorrowReviewItemDTO {
  readonly unit_id: string;
  readonly unit_type: LearningUnitType;
  readonly label: string;
  readonly due_at: string;
  readonly estimated_seconds: number;
  readonly retrievability_pct: number;
}

export interface TomorrowsFsrsPlanDTO {
  readonly due_tomorrow_count: number;
  readonly estimated_duration_seconds: number;
  readonly priority_items: readonly TomorrowReviewItemDTO[];
}

export interface IngestionReportDTO {
  readonly session_id: string;
  readonly abandoned: boolean;
  readonly error_nodes_created: number;
  readonly error_nodes_merged: number;
  readonly error_nodes_discarded: number;
  readonly active_chunks_created: number;
  readonly active_chunks_merged: number;
  readonly active_chunks_discarded: number;
  readonly online_self_repairs_counted: number;
  readonly episodic_summary_saved: boolean;
  readonly friction_event_recorded: boolean;
  readonly pending_occurrences_saved?: number;
  readonly pending_occurrences_promoted?: number;
  readonly discard_reasons: readonly string[];
}

export interface DailyDiagnosticSummaryResponse {
  readonly session_id: string;
  readonly status: "completed" | "abandoned";
  readonly duration_minutes: DurationMinutes;
  readonly session_mode: SessionMode;
  readonly session_track: SessionTrack;
  readonly modality: Modality;
  readonly active_production_seconds: number;
  readonly word_count: number;
  readonly xp_earned_session: number;
  readonly migrated_to_procedural: readonly MigratedUnitDTO[];
  readonly top_improvement_points: readonly ImprovementPointDTO[];
  readonly tomorrows_fsrs_plan: TomorrowsFsrsPlanDTO;
  readonly gamification: GamificationSnapshot;
  readonly ingestion_report: IngestionReportDTO;
  readonly completed_at: string;
}

/**
 * Slice 4 — Cognitive Telemetry Overview (PRD RF-05).
 */
export interface MigrationBreakdownDTO {
  readonly total_units: number;
  readonly procedural_units_count: number;
  readonly declarative_units_count: number;
  readonly migration_rate_pct: number;
  readonly avg_stability_days: number;
  readonly target_reached_count: number;
}

export interface RecurringGapItemDTO {
  readonly error_category: string;
  readonly occurrence_count: number;
  readonly active_count: number;
  readonly procedural_count: number;
  readonly avg_difficulty: number;
}

export interface DailyActiveVolumeDTO {
  readonly local_date: string;
  readonly active_minutes: number;
  readonly speaking_minutes: number;
  readonly writing_minutes: number;
  readonly sessions_count: number;
  readonly xp_earned: number;
}

export interface TelemetryOverviewResponse {
  readonly window_days: number;
  readonly user_id: string;
  readonly cefr_band: CefrBand;
  readonly migration: MigrationBreakdownDTO;
  readonly recurring_gaps_30d: readonly RecurringGapItemDTO[];
  readonly daily_active_minutes: readonly DailyActiveVolumeDTO[];
  readonly total_active_minutes_window: number;
  readonly total_sessions_window: number;
  readonly gamification: GamificationSnapshot;
}

/**
 * Auth & CEFR Onboarding Diagnostic Contracts (Phase 0 + docs/levelCEFR/JSONSchema.md).
 */
export type CefrErrorCategory =
  | "verb_tense"
  | "subject_verb_agreement"
  | "preposition"
  | "article_determiner"
  | "word_order"
  | "false_friend_l1"
  | "collocation_vocabulary"
  | "mechanics_spelling";

export type CefrInputModality = "text" | "audio_transcript";

export interface CefrCriterionScore {
  readonly level: CefrBand;
  readonly score: number;
  readonly evidence: string;
}

export interface CefrCriteriaBreakdown {
  readonly lexical_range: CefrCriterionScore;
  readonly grammatical_accuracy: CefrCriterionScore;
  readonly syntactic_complexity: CefrCriterionScore;
  readonly coherence_and_cohesion: CefrCriterionScore;
}

export interface CefrDetectedErrorItem {
  readonly original_span: string;
  readonly correction: string;
  readonly category: CefrErrorCategory;
  readonly explanation_pt: string;
}

export interface CefrEvaluationOutput {
  readonly cefr_level: CefrBand;
  readonly numeric_score: number;
  readonly confidence_score: number;
  readonly word_count: number;
  readonly criteria_breakdown: CefrCriteriaBreakdown;
  readonly gating_caps_triggered: readonly string[];
  readonly detected_errors: readonly CefrDetectedErrorItem[];
  readonly next_focus_pt: string;
}

export interface CefrProfileSnapshot {
  readonly cefr_level: CefrBand;
  readonly numeric_score: number;
  readonly confidence_score: number;
  readonly criteria_breakdown: CefrCriteriaBreakdown;
  readonly next_focus_pt: string;
  readonly gating_caps_triggered: readonly string[];
  readonly assessed_at: string;
}

export interface UserSessionDTO {
  readonly user_id: string;
  readonly username: string;
  readonly display_name: string;
  readonly onboarding_completed: boolean;
  readonly cefr_band: CefrBand | null;
  readonly timezone: string;
  readonly cefr_profile: CefrProfileSnapshot | null;
  readonly cognitive_profile?: CognitiveProfile;
}

export interface LoginRequest {
  readonly username: string;
  readonly password: string;
}

export interface AuthTokenResponse {
  readonly access_token: string;
  readonly token_type: "bearer";
  readonly expires_in_seconds: number;
  readonly user: UserSessionDTO;
}

export interface LogoutResponse {
  readonly logged_out: true;
}

export interface CefrAssessmentRequest {
  readonly input_modality: CefrInputModality;
  readonly task_prompt: string;
  readonly user_response: string;
}

export interface SkipCefrOnboardingRequest {
  readonly cefr_band?: CefrBand;
  readonly cognitive_profile?: CognitiveProfile;
}

export interface CefrOnboardingResponse {
  readonly assessment_id: string;
  readonly user_id: string;
  readonly input_modality: CefrInputModality;
  readonly assessed_at: string;
  readonly onboarding_completed: true;
  readonly persisted_error_nodes_count: number;
  readonly assessment: CefrEvaluationOutput;
}

/**
 * Music Immersion (YouTube Data API v3 + .LRC + Detective Challenge) contracts
 */
export type MusicTargetType = "phrasal_verb" | "idiom" | "slang" | "collocation";
export type MusicRegisterType = "informal" | "neutral" | "poetic" | "slang";
export type MusicTrackSource = "seed_catalog" | "youtube_api" | "manual";

export interface LrcLineDTO {
  readonly time: number;
  readonly text: string;
}

export interface SpokenToStandardDTO {
  readonly spoken: string;
  readonly standard: string;
}

export interface PublicDetectiveChallengeDTO {
  readonly question: string;
  readonly options: readonly string[];
  readonly correctIndex?: number | null;
  readonly contextClue?: string | null;
  readonly formNote?: string | null;
}

export interface MusicExcerptViewDTO {
  readonly excerpt_id: string;
  readonly track_id: string;
  readonly video_id: string;
  readonly cefr_band: string;
  readonly startSeconds: number;
  readonly endSeconds: number;
  readonly lines: readonly LrcLineDTO[];
  readonly target_phrase: string;
  readonly target_type: MusicTargetType;
  readonly target_register: MusicRegisterType;
  readonly spokenToStandard: readonly SpokenToStandardDTO[];
  readonly challenge: PublicDetectiveChallengeDTO;
  readonly completed: boolean;
  readonly last_is_correct: boolean | null;
  readonly saved_fsrs_unit_id: string | null;
  readonly practice_completed: boolean;
  readonly practice_sentence: string;
}

export interface MusicTrackWithExcerptsDTO {
  readonly track_id: string;
  readonly video_id: string;
  readonly title: string;
  readonly artist: string;
  readonly channel_title: string;
  readonly thumbnail_url: string;
  readonly duration_seconds: number;
  readonly embeddable: boolean;
  readonly cefr_band: string;
  readonly source: MusicTrackSource;
  readonly excerpts: readonly MusicExcerptViewDTO[];
}

export interface MusicCatalogResponse {
  readonly tracks: readonly MusicTrackWithExcerptsDTO[];
  readonly youtube_api_configured: boolean;
  readonly cefr_band: string;
  readonly tab_mode_active: boolean;
  readonly tab_recommended_excerpt_cap: number | null;
  readonly tab_break_interval: number | null;
  readonly gamification: GamificationSnapshot;
}

export interface MusicSearchRequest {
  readonly query: string;
  readonly max_results?: number;
}

export interface MusicSearchCandidateDTO {
  readonly video_id: string;
  readonly title: string;
  readonly channel_title: string;
  readonly thumbnail_url: string;
  readonly duration_seconds: number;
  readonly embeddable: boolean;
  readonly lrclib_synced_available: boolean;
  readonly inferred_artist: string;
  readonly inferred_track_title: string;
}

export interface MusicSearchResponse {
  readonly youtube_api_configured: boolean;
  readonly candidates: readonly MusicSearchCandidateDTO[];
}

export interface MusicCurateRequest {
  readonly video_id_or_url: string;
  readonly track_title?: string | null;
  readonly artist_name?: string | null;
  readonly raw_lrc_text?: string | null;
  readonly audio_offset_sec?: number;
  readonly target_cefr_band?: string | null;
}

export interface MusicCurateResponse {
  readonly track: MusicTrackWithExcerptsDTO;
  readonly lrc_source: "manual" | "lrclib" | "existing_track";
  readonly newly_generated_count: number;
}

export interface MusicAttemptRequest {
  readonly selected_index: number;
  readonly replays_count?: number;
  readonly save_to_fsrs?: boolean;
}

export interface MusicAttemptResponse {
  readonly excerpt_id: string;
  readonly is_correct: boolean;
  readonly selected_index: number;
  readonly correct_index: number;
  readonly context_clue: string;
  readonly form_note: string;
  readonly spoken_to_standard: readonly SpokenToStandardDTO[];
  readonly xp_awarded: number;
  readonly fsrs_unit_id: string | null;
  readonly fsrs_skipped_reason: string | null;
  /** v2 (p12): false when the learner chose "multiple choice only". */
  readonly practice_invited?: boolean;
  readonly gamification: GamificationSnapshot;
}

export interface MusicPracticeRequest {
  readonly mode: "written" | "shadowing";
  readonly sentence?: string;
}

export interface MusicPracticeResponse {
  readonly excerpt_id: string;
  readonly accepted: boolean;
  readonly feedback_pt: string;
  readonly xp_awarded: number;
  readonly fsrs_unit_id: string | null;
  readonly gamification: GamificationSnapshot;
}


/* -------------------------------------------------------------------------- */
/* v2 Learner profile (pedagogy-engine §7.2-§7.4)                              */
/* -------------------------------------------------------------------------- */

export type GoalStatus = "active" | "achieved" | "changed";
export type GoalCheckReason = "target_date_passed" | "inactivity" | "achievement_mention";

export interface SpeechNudgeDTO {
  readonly kind: "invite" | "reconnection";
  readonly message_pt: string;
  readonly task_pt?: string | null;
}

export interface PersonalGoal {
  readonly goal_id: string;
  readonly description: string;
  readonly target_date: string | null;
  readonly status: GoalStatus;
  readonly created_at: string;
  readonly closed_at: string | null;
}

export interface GoalCheckPrompt {
  readonly reason: GoalCheckReason;
  readonly message_pt: string;
}

export interface LevelChangeProposal {
  readonly proposal_id: string;
  readonly from_level: CefrBand;
  readonly to_level: CefrBand;
  readonly direction: "up" | "down";
  readonly signal: number;
  readonly evidence_count: number;
  readonly status: "pending" | "accepted" | "declined";
  readonly created_at: string;
  readonly responded_at: string | null;
}

export interface LearnerPreferences {
  readonly multiple_choice_only: boolean;
  readonly adaptations_disabled: boolean;
  readonly last_reminded_at?: string | null;
}

export interface LearnerProfileResponse {
  readonly cefr_band: CefrBand | null;
  readonly motivations: readonly string[];
  readonly motivation_prompt_due: boolean;
  readonly personal_goal: PersonalGoal | null;
  readonly goal_history: readonly PersonalGoal[];
  readonly goal_check: GoalCheckPrompt | null;
  readonly level_change_proposal: LevelChangeProposal | null;
  readonly preferences: LearnerPreferences;
  readonly preference_reminder_pt: string | null;
  readonly explicit_choice_warning: string | null;
}

export interface SetGoalRequest {
  readonly description: string;
  readonly target_date?: string | null;
}

export interface GoalCheckAnswerRequest {
  readonly status: GoalStatus;
  readonly new_target_date?: string | null;
}

export interface UpdateLearnerPreferencesRequest {
  readonly multiple_choice_only?: boolean;
  readonly adaptations_disabled?: boolean;
}

export interface SpeechNudgeAnswerResponse {
  readonly accepted: boolean;
  readonly consecutive_refusals: number;
  readonly cooldown_until: string | null;
  readonly message_pt: string;
}
