"""Google Drive spreadsheet listing (read-only) without any network access.

The picker is an owner convenience: it must never write, never request a Drive
write scope, and must report a missing grant clearly.
"""

from __future__ import annotations

import pytest

from intelligence.adapters import drive as drive_module
from intelligence.adapters.drive import GoogleDriveAdapter
from intelligence.errors import SourceError


class _Response:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


@pytest.fixture()
def google_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv(
        "GOOGLE_REDIRECT_URI",
        "http://127.0.0.1:8000/api/intelligence/owner/google/callback",
    )
    from intelligence.settings import get_settings

    get_settings(refresh=True)
    yield
    get_settings(refresh=True)


def _install(monkeypatch, *, get_status: int = 200, files_payload: dict | None = None) -> dict:
    calls: dict = {"posts": [], "gets": []}

    def fake_post(url, data=None, timeout=None, **kwargs):
        calls["posts"].append({"url": url, "data": dict(data or {})})
        return _Response(200, {"access_token": "access-token", "expires_in": 3600})

    def fake_get(url, headers=None, params=None, timeout=None, **kwargs):
        calls["gets"].append({"url": url, "headers": dict(headers or {}), "params": dict(params or {})})
        return _Response(get_status, files_payload or {"files": []})

    monkeypatch.setattr(drive_module.requests, "post", fake_post)
    monkeypatch.setattr(drive_module.requests, "get", fake_get)
    return calls


def test_listing_reads_spreadsheet_metadata_only(google_env, monkeypatch):
    calls = _install(
        monkeypatch,
        files_payload={
            "files": [
                {
                    "id": "sheet-abc",
                    "name": "EOC final",
                    "modifiedTime": "2026-11-30T10:00:00.000Z",
                    "owners": [{"displayName": "Owner"}],
                }
            ],
            "nextPageToken": "next-1",
        },
    )
    result = GoogleDriveAdapter(refresh_token="refresh").list_spreadsheets()

    # One token exchange, one Drive read: no write verb anywhere.
    assert [call["url"] for call in calls["posts"]] == ["https://oauth2.googleapis.com/token"]
    assert calls["posts"][0]["data"]["grant_type"] == "refresh_token"
    assert len(calls["gets"]) == 1
    drive_call = calls["gets"][0]
    assert drive_call["url"] == "https://www.googleapis.com/drive/v3/files"
    assert drive_call["headers"]["Authorization"] == "Bearer access-token"
    assert "mimeType = 'application/vnd.google-apps.spreadsheet'" in drive_call["params"]["q"]
    assert "trashed = false" in drive_call["params"]["q"]
    assert "content" not in drive_call["params"]["fields"]

    assert result["files"] == [
        {
            "id": "sheet-abc",
            "name": "EOC final",
            "modified_time": "2026-11-30T10:00:00.000Z",
            "created_time": "",
            "owner": "Owner",
        }
    ]
    assert result["next_page_token"] == "next-1"


def test_name_filter_is_escaped(google_env, monkeypatch):
    calls = _install(monkeypatch)
    GoogleDriveAdapter(refresh_token="refresh").list_spreadsheets(name_contains="O'Brien")
    query = calls["gets"][0]["params"]["q"]
    assert "name contains 'O\\'Brien'" in query


def test_missing_drive_scope_is_reported_as_reconnect(google_env, monkeypatch):
    _install(monkeypatch, get_status=403)
    with pytest.raises(SourceError) as caught:
        GoogleDriveAdapter(refresh_token="refresh").list_spreadsheets()
    assert "reconnect" in str(caught.value).lower()
    assert caught.value.detail == "drive_scope_missing_or_denied"


def test_listing_requires_a_connected_account(google_env):
    with pytest.raises(SourceError):
        GoogleDriveAdapter(refresh_token=None).list_spreadsheets()


def test_authorize_url_requests_only_read_scopes():
    from intelligence.eoc import router as router_module

    scopes = set(router_module.GOOGLE_SOURCE_SCOPES)
    assert scopes == {
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.metadata.readonly",
    }
    # No drive.file, no spreadsheets, no Drive write scope can slip in.
    assert all(scope.endswith(".readonly") for scope in scopes)


def test_adapter_never_claims_write_access():
    described = GoogleDriveAdapter(refresh_token="refresh").describe()
    assert described["read_only"] is True
    assert described["scope"] == "https://www.googleapis.com/auth/drive.metadata.readonly"
