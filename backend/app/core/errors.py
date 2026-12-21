import httpx


def oauth_error_code(error: str) -> str:
    """The provider's `?error=` as one of the codes the frontend knows. The
    raw value comes from the URL, so it is never copied into our redirect."""
    return "access_denied" if error == "access_denied" else "oauth_failed"


def is_youtube_quota_error(response: httpx.Response) -> bool:
    """Google answers 403, not 429, when the app's daily quota runs out."""
    if response.status_code != 403:
        return False
    try:
        reasons = {e.get("reason") for e in response.json()["error"]["errors"]}
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return bool(reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"})


class SpotifyRateLimitError(httpx.HTTPStatusError):
    """Spotify kept answering 429 (or asked for a longer wait than we're
    willing to hold a request open for).

    Subclasses HTTPStatusError so existing `except httpx.HTTPStatusError`
    blocks still cover it; main.py maps it to its own message.
    """

    def __init__(self, response: httpx.Response, retry_after: float | None):
        super().__init__("Spotify rate limit exceeded", request=response.request, response=response)
        self.retry_after = retry_after


class ExternalResponseError(Exception):
    """Spotify/YouTube answered 2xx but with a shape we don't recognize.

    Raised instead of letting a bare KeyError/TypeError surface as a raw 500
    — this is the failure mode when an external API changes (Spotify's
    Feb 2026 playlist migration renamed several fields). main.py maps it to
    a friendly 502.
    """
