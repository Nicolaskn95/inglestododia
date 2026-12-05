"""FastAPI routes for the learner profile (pedagogy-engine §7.2-§7.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from core.clock import ClockPort
from core.config import Settings, get_settings
from core.dependencies import get_clock, get_rag_repo
from features.auth.dependencies import require_onboarded_user
from features.auth.schemas import UserDocument
from features.learner_profile.schemas import (
    GoalCheckAnswerRequest,
    LearnerProfileResponse,
    LevelProposalAnswerRequest,
    SetGoalRequest,
    SetLevelRequest,
    SpeechNudgeAnswerRequest,
    SpeechNudgeAnswerResponse,
    UpdateLearnerPreferencesRequest,
    UpdateMotivationsRequest,
)
from features.learner_profile.service import LearnerProfileError, LearnerProfileService
from features.memory_rag.repository import MemoryRAGRepositoryPort

router = APIRouter(prefix="/api/v1/profile", tags=["learner-profile"])


def get_learner_profile_service(
    rag_repo: MemoryRAGRepositoryPort = Depends(get_rag_repo),
    clock: ClockPort = Depends(get_clock),
    settings: Settings = Depends(get_settings),
) -> LearnerProfileService:
    """Compose LearnerProfileService with explicit dependencies."""
    return LearnerProfileService(repository=rag_repo, clock=clock, settings=settings)


def _conflict(error: LearnerProfileError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))


@router.get("", response_model=LearnerProfileResponse, summary="Learner profile and questions")
async def get_profile_endpoint(
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Return motivations, goal, pending goal check, level proposal and preferences."""
    return await service.get_profile_view(
        user_id=current_user.user_id, default_timezone=current_user.timezone
    )


@router.put("/motivations", response_model=LearnerProfileResponse)
async def update_motivations_endpoint(
    payload: UpdateMotivationsRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Replace the learner's motivations (optional, revisitable)."""
    return await service.update_motivations(
        user_id=current_user.user_id,
        motivations=payload.motivations,
        default_timezone=current_user.timezone,
    )


@router.post("/motivations/skip", response_model=LearnerProfileResponse)
async def skip_motivations_endpoint(
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Skip the motivations question for now; it comes back later."""
    return await service.skip_motivations(
        user_id=current_user.user_id, default_timezone=current_user.timezone
    )


@router.put("/goal", response_model=LearnerProfileResponse)
async def set_goal_endpoint(
    payload: SetGoalRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Set a new personal goal (the previous one moves to the history)."""
    return await service.set_goal(
        user_id=current_user.user_id, request=payload, default_timezone=current_user.timezone
    )


@router.post("/goal/check", response_model=LearnerProfileResponse)
async def answer_goal_check_endpoint(
    payload: GoalCheckAnswerRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Answer a goal check: achieved, changed, or still active."""
    try:
        return await service.answer_goal_check(
            user_id=current_user.user_id, request=payload, default_timezone=current_user.timezone
        )
    except LearnerProfileError as error:
        raise _conflict(error) from error


@router.post("/level-proposal", response_model=LearnerProfileResponse)
async def answer_level_proposal_endpoint(
    payload: LevelProposalAnswerRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Accept or decline the pending level change; the level only changes on accept."""
    try:
        return await service.answer_level_proposal(
            user_id=current_user.user_id,
            accept=payload.accept,
            default_timezone=current_user.timezone,
        )
    except LearnerProfileError as error:
        raise _conflict(error) from error


@router.put("/level", response_model=LearnerProfileResponse)
async def set_level_endpoint(
    payload: SetLevelRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Manually adjust the level at any time."""
    return await service.set_level(
        user_id=current_user.user_id,
        level=payload.cefr_band,
        default_timezone=current_user.timezone,
    )


@router.patch("/preferences", response_model=LearnerProfileResponse)
async def update_preferences_endpoint(
    payload: UpdateLearnerPreferencesRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> LearnerProfileResponse:
    """Toggle permanent preferences (explicit choices, with a short warning)."""
    return await service.update_preferences(
        user_id=current_user.user_id, request=payload, default_timezone=current_user.timezone
    )


@router.post("/speech-nudge", response_model=SpeechNudgeAnswerResponse)
async def answer_speech_nudge_endpoint(
    payload: SpeechNudgeAnswerRequest,
    current_user: UserDocument = Depends(require_onboarded_user),
    service: LearnerProfileService = Depends(get_learner_profile_service),
) -> SpeechNudgeAnswerResponse:
    """Accept or decline the speaking invitation; declining has no effect on progress."""
    return await service.answer_speech_nudge(
        user_id=current_user.user_id,
        accepted=payload.accepted,
        is_tab=current_user.cognitive_profile == "tab_support",
    )
