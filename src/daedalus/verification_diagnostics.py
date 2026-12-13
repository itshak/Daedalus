"""Fixed, nonsecret verification-rejection diagnostics shared by server and UI."""

from enum import StrEnum
from json import JSONDecodeError


class VerificationFailureReason(StrEnum):
    SESSION_NOT_AUTHENTICATED = "session_not_authenticated"
    WORLD_MISMATCH = "world_mismatch"
    WORLD_LANGUAGE_MISMATCH = "world_language_mismatch"
    PLAYER_MISMATCH = "player_mismatch"
    SESSION_OPEN = "session_open"
    SESSION_NETWORK_FAILURE = "session_network_failure"
    SESSION_RESPONSE_INVALID = "session_response_invalid"
    SESSION_INPUT_REJECTED = "session_input_rejected"
    SESSION_LOCAL_ACCOUNT_MISSING = "session_local_account_missing"
    SESSION_LOCAL_ACCOUNT_AMBIGUOUS = "session_local_account_ambiguous"
    SESSION_REFUSED = "session_refused"
    SESSION_ACCOUNT_UNAVAILABLE = "session_account_unavailable"
    BINDING_LOOKUP = "binding_lookup"
    IDENTITY_CHECK = "identity_check"
    PROTECTED_STORAGE = "protected_storage"


_DETAIL = {
    VerificationFailureReason.SESSION_NOT_AUTHENTICATED: "the server could not confirm an authenticated session",
    VerificationFailureReason.WORLD_MISMATCH: "the verified world differs from the configured world",
    VerificationFailureReason.WORLD_LANGUAGE_MISMATCH: "the verified world language differs from the configured language",
    VerificationFailureReason.PLAYER_MISMATCH: "the verified player differs from the configured player",
    VerificationFailureReason.SESSION_OPEN: "the server could not establish a session for verification",
    VerificationFailureReason.SESSION_NETWORK_FAILURE: "a server-side network or transport failure interrupted verification",
    VerificationFailureReason.SESSION_RESPONSE_INVALID: "the upstream response could not be interpreted for verification",
    VerificationFailureReason.SESSION_INPUT_REJECTED: "the session initialization encountered an invalid value",
    VerificationFailureReason.SESSION_LOCAL_ACCOUNT_MISSING: "the server has no matching local account record; operator review is required",
    VerificationFailureReason.SESSION_LOCAL_ACCOUNT_AMBIGUOUS: "the local account selection is ambiguous; operator review is required",
    VerificationFailureReason.SESSION_REFUSED: "the upstream engine rejected the session",
    VerificationFailureReason.SESSION_ACCOUNT_UNAVAILABLE: "the upstream engine reported that the account is unavailable",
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

# Only these fixed upstream failures have an unambiguous interpretation. Do not
# expose arbitrary exception strings, request details, response bodies or URLs.
_UPSTREAM_REFUSALS = frozenset({
    ("No valid previously saved world cookies match the requested account. "
     "Manual login recovery is required; no new login was attempted."),
    "Game login failed (session immediately expired).",
})


def classify_session_failure(error: Exception) -> VerificationFailureReason:
    """Classify known failures at the adapter boundary without changing authentication."""
    if isinstance(error, JSONDecodeError):
        return VerificationFailureReason.SESSION_RESPONSE_INVALID
    if isinstance(error, (ConnectionError, TimeoutError)):
        return VerificationFailureReason.SESSION_NETWORK_FAILURE
    if isinstance(error, RuntimeError):
        message = str(error)
        if message.startswith("Network/proxy error connecting to "):
            return VerificationFailureReason.SESSION_NETWORK_FAILURE
        if message == "The account is in vacation mode.":
            return VerificationFailureReason.SESSION_ACCOUNT_UNAVAILABLE
        if message in _UPSTREAM_REFUSALS:
            return VerificationFailureReason.SESSION_REFUSED
    if isinstance(error, ValueError):
        message = str(error)
        if (
            message == "No saved accounts found. Please log in interactively first."
            or (message.startswith("No saved session found for '")
                and message.endswith("'. Please log in interactively first."))
        ):
            return VerificationFailureReason.SESSION_LOCAL_ACCOUNT_MISSING
        if (message.startswith("Multiple saved accounts found (")
                and message.endswith("); please specify --email.")):
            return VerificationFailureReason.SESSION_LOCAL_ACCOUNT_AMBIGUOUS
        return VerificationFailureReason.SESSION_INPUT_REJECTED
    return VerificationFailureReason.SESSION_OPEN


# A second browser cannot repair a confirmed backend transport, parsing,
# configuration, protected-storage, or account-availability failure.
SERVER_FAILURE_MESSAGES = frozenset(rejection_message(reason) for reason in (
    VerificationFailureReason.SESSION_NETWORK_FAILURE,
    VerificationFailureReason.SESSION_RESPONSE_INVALID,
    VerificationFailureReason.SESSION_INPUT_REJECTED,
    VerificationFailureReason.SESSION_LOCAL_ACCOUNT_MISSING,
    VerificationFailureReason.SESSION_LOCAL_ACCOUNT_AMBIGUOUS,
    VerificationFailureReason.SESSION_ACCOUNT_UNAVAILABLE,
    VerificationFailureReason.BINDING_LOOKUP,
    VerificationFailureReason.PROTECTED_STORAGE,
))
