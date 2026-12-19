"""Exception types raised by the :mod:`dgeg_plants` package."""

from __future__ import annotations


class DgegPlantsError(Exception):
    """Base class for all errors raised by this package."""


class DgegPlantsHTTPError(DgegPlantsError):
    """Raised when the map server answers with an error status (400 or more)."""

    def __init__(self, status_code: int, url: str, message: str = "") -> None:
        """Store the request's context alongside the readable message.

        Args:
            status_code: HTTP status code returned by the server.
            url: The URL that failed, without its query.
            message: The server's explanation, if it gave one.
        """
        # Kept as attributes so callers can branch on them without parsing
        # the formatted message.
        self.status_code = status_code
        self.url = url
        self.detail = message
        detail = f": {message}" if message else ""
        super().__init__(f"DGEG request to {url} failed [{status_code}]{detail}")


class QueryError(DgegPlantsError):
    """Raised when the map server refuses a query.

    ArcGIS answers a query it cannot run (an unknown field, a malformed
    ``where`` clause) with HTTP 200 and an ``error`` object; this carries
    its code and message.
    """

    def __init__(self, code: int | None, message: str, details: list[str]) -> None:
        """Store the server's error.

        Args:
            code: The error code ArcGIS gave (often 400).
            message: Its message (``Failed to execute query.``).
            details: Any further lines it gave.
        """
        self.code = code
        self.message = message
        self.details = details
        extra = f" ({'; '.join(details)})" if details else ""
        super().__init__(
            f"The map server refused the query [{code}]: {message}{extra} "
            "Check the field names (see fields()) and the where clause."
        )


class BlockedError(DgegPlantsError):
    """Raised when the server answers with a web page instead of data.

    The client does not try to get past a block or a challenge: wait, slow
    down, or use DGEG's map viewer in a browser.
    """
