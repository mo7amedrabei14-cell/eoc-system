"""Google Drive spreadsheet discovery (read-only metadata).

Only the Owner settings screen uses this: it lists spreadsheets so a source can
be chosen by name instead of pasting an id. It requires
``drive.metadata.readonly`` -- file metadata only. This module has no download,
create, update, delete or permission verb, and never returns credentials.

Required scope: ``https://www.googleapis.com/auth/drive.metadata.readonly``.
An older connection that granted only ``spreadsheets.readonly`` cannot list
files; Google answers ``403`` and the owner must reconnect to grant the extra
read-only scope.
"""

from __future__ import annotations

import time
from typing import Any

import requests

from intelligence.errors import SourceError
from intelligence.settings import get_settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
FILES_URL = "https://www.googleapis.com/drive/v3/files"
SPREADSHEET_MIME = "application/vnd.google-apps.spreadsheet"

# Metadata only: id, name, dates and owner display name. No content fields.
_FIELDS = "nextPageToken,files(id,name,modifiedTime,createdTime,owners(displayName))"


def _escape_query_value(value: str) -> str:
    """Escape a literal for Drive's ``name contains '...'`` clause."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


class GoogleDriveAdapter:
    """Read-only Drive listing bound to one stored refresh token."""

    kind = "google_drive"

    def __init__(
        self,
        *,
        refresh_token: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        timeout_s: float = 20.0,
    ):
        self.refresh_token = refresh_token
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_s = timeout_s

    # ── auth ──
    def _access(self) -> str:
        if not self.refresh_token:
            raise SourceError(
                "Google is not connected; the owner must connect an account first.",
                detail="refresh token absent",
            )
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
        token = (response.json() or {}).get("access_token")
        if not token:
            raise SourceError("Google returned no access token.")
        return token

    # ── contract ──
    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "capability": "list_spreadsheets",
            "scope": "https://www.googleapis.com/auth/drive.metadata.readonly",
            "read_only": True,
        }

    def list_spreadsheets(
        self,
        *,
        name_contains: str = "",
        page_token: str = "",
        page_size: int = 50,
    ) -> dict[str, Any]:
        """List spreadsheet files the connected account can read.

        Read-only: two GET attempts at most (one retry for 429/5xx).
        """
        query = f"mimeType = '{SPREADSHEET_MIME}' and trashed = false"
        needle = (name_contains or "").strip()[:100]
        if needle:
            query += f" and name contains '{_escape_query_value(needle)}'"
        params = {
            "q": query,
            "pageSize": max(1, min(int(page_size or 50), 100)),
            "orderBy": "modifiedTime desc",
            "fields": _FIELDS,
            # Shared drives are still only listed, never modified.
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token:
            params["pageToken"] = page_token

        token = self._access()
        for attempt in range(2):
            try:
                response = requests.get(
                    FILES_URL,
                    headers={"Authorization": f"Bearer {token}"},
                    params=params,
                    timeout=self.timeout_s,
                )
            except requests.RequestException as exc:
                if attempt == 1:
                    raise SourceError("Google Drive is unreachable.") from exc
                time.sleep(0.6)
                continue

            if response.status_code == 200:
                data = response.json() or {}
                files = []
                for item in data.get("files", []) or []:
                    owners = item.get("owners") or []
                    files.append(
                        {
                            "id": str(item.get("id") or ""),
                            "name": str(item.get("name") or ""),
                            "modified_time": item.get("modifiedTime") or "",
                            "created_time": item.get("createdTime") or "",
                            "owner": (owners[0].get("displayName") if owners else "") or "",
                        }
                    )
                return {
                    "files": files,
                    "next_page_token": data.get("nextPageToken") or "",
                }
            if response.status_code == 401:
                raise SourceError("Google authorization expired or was revoked.")
            if response.status_code == 403:
                raise SourceError(
                    "The Google grant cannot list Drive files; reconnect to grant "
                    "read-only Drive metadata access.",
                    detail="drive_scope_missing_or_denied",
                )
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 0:
                    time.sleep(1.2)
                    continue
                raise SourceError(
                    "Google Drive rate-limited or unavailable.",
                    detail=f"status={response.status_code}",
                )
            raise SourceError(
                "Unexpected Google Drive response.", detail=f"status={response.status_code}"
            )
        raise SourceError("Google Drive request failed.")


__all__ = ["GoogleDriveAdapter", "SPREADSHEET_MIME"]
