"""Request-local read observations for Daedalus reviewed previews."""
import re
import time

from urllib.parse import parse_qsl

from ikabot.config import city_url


class PreviewReads:
    """Read-only, request-scoped reuse of exact upstream city reads."""
    def __init__(self, session, *, budget=80):
        self._session = session
        self._deadline = time.monotonic() + budget
        self._pages = {}
        self.padre = getattr(session, "padre", False)
        self.username = session.username
        self.mundo = session.mundo
        self.servidor = session.servidor
        self._daedalus_cookies_only = getattr(session, "_daedalus_cookies_only", False) is True

    def time_remaining(self):
        return self._deadline - time.monotonic()

    def get(self, url="", **kwargs):
        # Even an ordinary CLI session must not turn this into a write path.
        params = kwargs.get("params") or {}
        if (not isinstance(url, str) or not isinstance(params, dict)
                or any(str(k).casefold() in {"action", "function"}
                       for k, _ in parse_qsl(url, keep_blank_values=True) + list(params.items()))):
            raise ValueError("Unsupported preview GET action")
        cacheable = not kwargs and (url == "" or url == "view=merchantNavy"
                                   or re.fullmatch(re.escape(city_url) + r"[0-9]{1,12}", url))
        if self.time_remaining() <= 0:
            raise TimeoutError("Preview exceeded its read budget")
        if cacheable and url in self._pages:
            return self._pages[url]
        result = self._session.get(url, **kwargs) if url else self._session.get(**kwargs)
        if self.time_remaining() <= 0:
            raise TimeoutError("Preview exceeded its read budget")
        if cacheable:
            self._pages[url] = result
        return result

    def post(self, url="", **kwargs):
        # Preserve existing audited AJAX read forms, not a general POST proxy.
        from ikabot.helpers.nativeReadForms import validate_params, validate_url

        params = kwargs.get("params")
        if set(kwargs) - {"params", "noIndex", "retry_on_failure"}:
            raise ValueError("Unsupported preview read options")
        if params is not None and not url:
            validate_params(params, noIndex=kwargs.get("noIndex", False))
        elif isinstance(url, str) and params is None:
            from ikabot.config import actionRequest
            if not re.fullmatch(
                r"view=militaryAdvisor&oldView=city&oldBackgroundView=city&backgroundView=city"
                r"&currentCityId=[1-9][0-9]{0,11}&actionRequest=" + re.escape(actionRequest) + r"&ajax=1",
                url,
            ) or kwargs.get("noIndex", False):
                validate_url(url, noIndex=kwargs.get("noIndex", False))
        else:
            raise ValueError("Unsupported preview read form")
        if self.time_remaining() <= 0:
            raise TimeoutError("Preview exceeded its read budget")
        result = self._session.post(url, **kwargs) if url else self._session.post(**kwargs)
        if self.time_remaining() <= 0:
            raise TimeoutError("Preview exceeded its read budget")
        return result

    def getSessionData(self):
        # Only the existing noninteractive construction reduction flag is
        # needed. Do not copy or expose unrelated local session metadata.
        data = self._session.getSessionData()
        return {"reduccion_inv_max": True} if "reduccion_inv_max" in data else {}


def preview_reads(function):
    """One short-lived snapshot; nested reviewed helpers share it.

    Start/dispatch callers obtain a new observation on each invocation.
    Never apply this decorator to executors, waits or recovery readbacks.
    """
    from functools import wraps
    from ikabot.helpers import pedirInfo

    @wraps(function)
    def wrapped(session, *args, **kwargs):
        if isinstance(session, PreviewReads):
            return function(session, *args, **kwargs)
        pedirInfo.ids_cache = None
        try:
            return function(PreviewReads(session), *args, **kwargs)
        finally:
            pedirInfo.ids_cache = None

    return wrapped
