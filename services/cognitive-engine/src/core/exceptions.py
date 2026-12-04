"""Domain and guardrail exceptions for the cognitive-engine service."""

from __future__ import annotations


class CognitiveEngineError(Exception):
    """Base domain exception mapped to structured HTTP error responses."""

    default_code: str = "COGNITIVE_ENGINE_ERROR"
    status_code: int = 422

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message: str = message
        self.code: str = code or self.default_code
        self.details: dict[str, object] | None = details


class InvalidStateTransitionError(CognitiveEngineError):
    """Raised when a forbidden FSM transition is attempted on an ErrorNode."""

    default_code: str = "INVALID_STATE_TRANSITION"
    status_code: int = 422


class UnchangedOrEmptyAttemptError(CognitiveEngineError):
    """Raised when a Stage 1 attempt is empty, punctuation-only, or unchanged."""

    default_code: str = "UNCHANGED_OR_EMPTY_ATTEMPT"
    status_code: int = 422


class SecurityInvariantError(CognitiveEngineError):
    """Raised when a pedagogical security invariant (e.g., Stage 1 target leak) fails."""

    default_code: str = "SECURITY_INVARIANT_VIOLATION"
    status_code: int = 500


class VectorPollutionError(CognitiveEngineError):
    """Raised when non-atomic content or raw transcripts enter the vector store."""

    default_code: str = "VECTOR_POLLUTION_REJECTED"
    status_code: int = 422


class NoticingWindowExpiredError(CognitiveEngineError):
    """Raised when a Noticing confirmation arrives after the 120-second window."""

    default_code: str = "NOTICING_WINDOW_EXPIRED"
    status_code: int = 422


class ResourceNotFoundError(CognitiveEngineError):
    """Raised when a requested domain entity cannot be found."""

    default_code: str = "RESOURCE_NOT_FOUND"
    status_code: int = 404


class AuthenticationError(CognitiveEngineError):
    """Raised when credentials or Bearer JWT tokens are missing, invalid, or expired."""

    default_code: str = "AUTH_INVALID_CREDENTIALS"
    status_code: int = 401


class OnboardingRequiredError(CognitiveEngineError):
    """Raised when a user accesses learning endpoints before completing CEFR onboarding."""

    default_code: str = "ONBOARDING_REQUIRED"
    status_code: int = 403


class ExternalServiceError(CognitiveEngineError):
    """Raised when an upstream integration (YouTube API, Gemini, LRCLIB) fails."""

    default_code: str = "EXTERNAL_SERVICE_ERROR"
    status_code: int = 502
