"""Google Sheets source adapter (read-only).

Authentication options, in order of preference:

1. OAuth refresh token (scope ``spreadsheets.readonly``) — stored encrypted in
   the intelligence namespace, never sent to the browser or the model.
2. API key — only works for a sheet shared as "anyone with the link".

The adapter never writes to the spreadsheet and never returns credentials.
"""

from __future__ import annotations

import time
from typing import Any

import requests

from intelligence.contracts import SourcePayload, SourceTab
from intelligence.errors import SourceError
from intelligence.settings import get_settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"


class GoogleSheetsAdapter:
    kind = "google_sheets"

    def __init__(
        self,
        *,
        spreadsheet_id: str,
        tab: str = "",
        refresh_token: str | None = None,
        api_key: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        timeout_s: float = 25.0,
    ):
        if not spreadsheet_id:
            raise SourceError("A spreadsheet id is required.")
        self.spreadsheet_id = spreadsheet_id
        self.tab = tab
        self.refresh_token = refresh_token
        self.api_key = api_key
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_s = timeout_s
        self._access_token: str | None = None
        self._token_expiry: float = 0.0

    # ── auth ──
    def _access(self) -> str | None:
        if not self.refresh_token:
            return None
        if self._access_token and time.monotonic() < self._token_expiry - 60:
            return self._access_token

        settings = get_settings()
        client_id = self.client_id or settings.google_client_id
        client_secret = self.client_secret or settings.google_client_secret
        if not (client_id and client_secret):
            raise SourceError(
                "Google OAuth client credentials are not configured.",
                detail="GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET missing",
            )
        try:
            response = requests.post(
                TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": self.refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=self.timeout_s,
            )
        except requests.RequestException as exc:
            raise SourceError("Could not reach Google's token endpoint.") from exc

        if response.status_code != 200:
            # Never include the response body: it can echo request context.
            raise SourceError(
                "Google authorization failed; the stored grant may be revoked.",
                detail=f"token_status={response.status_code}",
            )
        data = response.json()
        self._access_token = data.get("access_token")
        if not self._access_token:
            raise SourceError("Google returned no access token.")
        self._token_expiry = time.monotonic() + int(data.get("expires_in") or 3600)
        return self._access_token

    def _headers(self) -> dict:
        token = self._access()
        if token:
            return {"Authorization": f"Bearer {token}"}
        if self.api_key:
            return {"X-Goog-Api-Key": self.api_key}
        raise SourceError(
            "No Google credentials are available for this source.",
            detail="refresh token and api key both absent",
        )

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{API_BASE}/{self.spreadsheet_id}{path}"
        for attempt in range(2):
            try:
                response = requests.get(
                    url, headers=self._headers(), params=params or {}, timeout=self.timeout_s
                )
            except requests.RequestException as exc:
                if attempt == 1:
                    raise SourceError("Google Sheets is unreachable.") from exc
                time.sleep(0.6)
                continue

            if response.status_code == 200:
                return response.json()
            if response.status_code == 401:
                raise SourceError("Google authorization expired or was revoked.")
            if response.status_code == 403:
                raise SourceError(
                    "The Google account cannot read this spreadsheet (permission denied)."
                )
            if response.status_code == 404:
                raise SourceError("Spreadsheet or tab not found.")
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 0:
                    time.sleep(1.2)
                    continue
                raise SourceError("Google Sheets rate-limited or unavailable.",
                                  detail=f"status={response.status_code}")
            raise SourceError("Unexpected Google Sheets response.",
                              detail=f"status={response.status_code}")
        raise SourceError("Google Sheets request failed.")

    # ── contract ──
    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "spreadsheet_id": self.spreadsheet_id,
            "tab": self.tab,
            "auth": "oauth_refresh_token" if self.refresh_token else ("api_key" if self.api_key else "none"),
            "read_only": True,
        }

    def list_tabs(self) -> list[SourceTab]:
        data = self._get("", {"fields": "sheets.properties(title,gridProperties(rowCount,columnCount))"})
        tabs: list[SourceTab] = []
        for sheet in data.get("sheets", []):
            props = sheet.get("properties", {})
            title = props.get("title", "")
            grid = props.get("gridProperties", {})
            header_rows = self._try_headers(title)
            tabs.append(
                SourceTab(
                    name=title,
                    headers=header_rows,
                    row_count=int(grid.get("rowCount") or 0),
                )
            )
        return tabs

    def _try_headers(self, tab: str) -> list[str]:
        """Best-effort first row for the configuration screen."""
        try:
            payload = self.fetch(tab, max_rows=1)
            return payload.headers
        except SourceError:
            return []

    def fetch(self, tab: str, *, max_rows: int | None = None) -> SourcePayload:
        target = tab or self.tab
        if not target:
            raise SourceError("No tab was selected for this source.")
        params = {
            "majorDimension": "ROWS",
            # UNFORMATTED_VALUE keeps numbers numeric and dates as serials, which
            # the transformer parses explicitly instead of trusting formatting.
            "valueRenderOption": "UNFORMATTED_VALUE",
            "dateTimeRenderOption": "SERIAL_NUMBER",
        }
        data = self._get(f"/values/{requests.utils.quote(target, safe='')}", params)
        values: list[list[Any]] = data.get("values") or []
        if not values:
            return SourcePayload(tab=target, headers=[], rows=[], fetched_at=_now(),
                                 source_revision=f"rows=0")
        headers = ["" if v is None else str(v) for v in values[0]]
        rows = values[1:]
        if max_rows is not None:
            rows = rows[:max_rows]
        revision = f"rows={len(rows)};cols={len(headers)}"
        return SourcePayload(tab=target, headers=headers, rows=rows, fetched_at=_now(),
                             source_revision=revision)


def _now() -> str:
    from intelligence.eoc.repository import now_iso

    return now_iso()


__all__ = ["GoogleSheetsAdapter"]
