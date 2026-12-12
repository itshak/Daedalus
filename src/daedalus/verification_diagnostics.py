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
    PROVIDER_RESTRICTED = "provider_restricted"
    SESSION_RESPONSE_INVALID = "session_response_invalid"
    SESSION_INPUT_REJECTED = "session_input_rejected"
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
    VerificationFailureReason.PROVIDER_RESTRICTED: "the provider restricted access; supported resolution is required",
    VerificationFailureReason.SESSION_NETWORK_FAILURE: "a server-side network or transport failure interrupted verification",
    VerificationFailureReason.SESSION_RESPONSE_INVALID: "the upstream response could not be interpreted for verification",
    VerificationFailureReason.SESSION_INPUT_REJECTED: "the session initialization encountered an invalid value",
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
    # The server/client-only distribution can be installed without the
    # optional engine HTTP library. Import it only at classification time.
    if isinstance(error, JSONDecodeError):
        return VerificationFailureReason.SESSION_RESPONSE_INVALID
    if isinstance(error, (ConnectionError, TimeoutError)):
        return VerificationFailureReason.SESSION_NETWORK_FAILURE
    try:
        from requests.exceptions import HTTPError, RequestException
    except ImportError:
        pass
    else:
        if isinstance(error, HTTPError) and error.response is not None:
            if error.response.status_code in (403, 429):
                return VerificationFailureReason.PROVIDER_RESTRICTED
            return VerificationFailureReason.SESSION_RESPONSE_INVALID
        if isinstance(error, RequestException):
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
        return VerificationFailureReason.SESSION_INPUT_REJECTED
    return VerificationFailureReason.SESSION_OPEN


# A second browser cannot repair a confirmed backend transport, parsing,
# configuration, protected-storage, or account-availability failure.
SERVER_FAILURE_MESSAGES = frozenset(rejection_message(reason) for reason in (
    VerificationFailureReason.SESSION_NETWORK_FAILURE,
    VerificationFailureReason.SESSION_RESPONSE_INVALID,
    VerificationFailureReason.SESSION_INPUT_REJECTED,
    VerificationFailureReason.SESSION_ACCOUNT_UNAVAILABLE,
    VerificationFailureReason.BINDING_LOOKUP,
    VerificationFailureReason.PROTECTED_STORAGE,
))


# Stop signals are fixed values only; no raw response or exception is exported.
def suspension_reason(reason: VerificationFailureReason) -> str | None:
    if reason is VerificationFailureReason.PROVIDER_RESTRICTED:
        return "provider_restricted"
    if reason is VerificationFailureReason.SESSION_NETWORK_FAILURE:
        return "transport_unavailable"
    if reason in (
        VerificationFailureReason.SESSION_RESPONSE_INVALID,
        VerificationFailureReason.SESSION_OPEN,
        VerificationFailureReason.IDENTITY_CHECK,
    ):
        return "inconclusive"
    return None


_STOP_EXIT_CODES = {20: "provider_restricted", 21: "transport_unavailable", 22: "inconclusive"}


def upstream_failure_exit_code(error: Exception) -> int:
    reason = suspension_reason(classify_session_failure(error))
    return next((code for code, value in _STOP_EXIT_CODES.items() if value == reason), 1)


def upstream_exit_reason(code: int) -> str | None:
    return _STOP_EXIT_CODES.get(code)


UPSTREAM_VERIFICATION_STOP_MESSAGES = frozenset(
    rejection_message(reason) for reason in VerificationFailureReason if suspension_reason(reason)
)
