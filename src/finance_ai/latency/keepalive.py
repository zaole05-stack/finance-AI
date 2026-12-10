"""HTTP-Client für den Poller: eine gehaltene Verbindung, kurzer Timeout.

Gemessen am 06.12.2026 von diesem Rechner: eine neue Verbindung je Abruf
kostet 140–330 ms, eine gehaltene 40–60 ms. Einzelne Abrufe hingen 2,7 s bis
17,9 s. Darum kein langer Timeout mit Wiederholungen wie in `EdgarClient`:
Ein hängender Abruf wird nach `timeout` abgebrochen, der nächste baut die
Verbindung neu auf.

Ein Client ist nicht thread-sicher. Jeder Thread bekommt seinen eigenen.
"""

from __future__ import annotations

import http.client
import time
from urllib.parse import urlsplit


class KeepAliveClient:
    def __init__(
        self, user_agent: str, timeout: float = 2.0, min_interval: float = 0.2, retries: int = 0
    ):
        if "@" not in user_agent:
            raise ValueError("Der User-Agent braucht eine Kontaktadresse")
        self._user_agent = user_agent
        self._timeout = timeout
        self._min_interval = min_interval
        self._retries = retries
        self._last_request = 0.0
        self._conn: http.client.HTTPConnection | None = None
        self._origin: tuple[str, str] | None = None

    def get(self, url: str) -> str | None:
        """Text der Seite, None bei 404. Andere Fehler als OSError."""
        for attempt in range(self._retries + 1):
            try:
                return self._get_once(url)
            except (OSError, http.client.HTTPException) as err:
                self.close()
                if attempt == self._retries:
                    raise err if isinstance(err, OSError) else OSError(str(err)) from err
        raise AssertionError("unerreichbar")

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _connection(self, scheme: str, host: str) -> http.client.HTTPConnection:
        if self._conn is None or self._origin != (scheme, host):
            self.close()
            cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
            self._conn, self._origin = cls(host, timeout=self._timeout), (scheme, host)
        return self._conn

    def _get_once(self, url: str) -> str | None:
        wait = self._last_request + self._min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        conn = self._connection(parts.scheme, parts.netloc)
        try:
            conn.request("GET", path, headers={
                "User-Agent": self._user_agent, "Accept-Encoding": "identity",
            })
            response = conn.getresponse()
            body = response.read()
        finally:
            self._last_request = time.monotonic()
        if response.status == 404:
            return None
        if response.status >= 400:
            raise OSError(f"HTTP {response.status} für {parts.path}")
        return body.decode("utf-8", errors="replace")
