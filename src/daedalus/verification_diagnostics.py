"""Fixed, nonsecret verification-rejection diagnostics shared by server and UI."""

from enum import StrEnum


class VerificationFailureReason(StrEnum):
    SESSION_NOT_AUTHENTICATED = "session_not_authenticated"
    WORLD_MISMATCH = "world_mismatch"
    WORLD_LANGUAGE_MISMATCH = "world_language_mismatch"
    PLAYER_MISMATCH = "player_mismatch"
    SESSION_OPEN = "session_open"
    BINDING_LOOKUP = "binding_lookup"
    IDENTITY_CHECK = "identity_check"
    PROTECTED_STORAGE = "protected_storage"


_DETAIL = {
    VerificationFailureReason.SESSION_NOT_AUTHENTICATED: "the server could not confirm an authenticated session",
    VerificationFailureReason.WORLD_MISMATCH: "the verified world differs from the configured world",
    VerificationFailureReason.WORLD_LANGUAGE_MISMATCH: "the verified world language differs from the configured language",
    VerificationFailureReason.PLAYER_MISMATCH: "the verified player differs from the configured player",
    VerificationFailureReason.SESSION_OPEN: "the server could not establish a session for verification",
    VerificationFailureReason.BINDING_LOOKUP: "the protected account binding could not be read",
    VerificationFailureReason.IDENTITY_CHECK: "the identity check could not be completed",
    VerificationFailureReason.PROTECTED_STORAGE: "the protected account state could not be saved",
}


def rejection_message(reason: VerificationFailureReason) -> str:
    return "Server did not verify the exact game account; login was not accepted: " + _DETAIL[reason]


VERIFICATION_REJECTION_MESSAGES = frozenset(rejection_message(reason) for reason in VerificationFailureReason)

IDENTITY_MISMATCH_MESSAGES = frozenset(rejection_message(reason) for reason in (
    VerificationFailureReason.PLAYER_MISMATCH,
    VerificationFailureReason.WORLD_MISMATCH,
    VerificationFailureReason.WORLD_LANGUAGE_MISMATCH,
))
