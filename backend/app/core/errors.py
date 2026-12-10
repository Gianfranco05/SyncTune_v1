import httpx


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
