"""Async client for the subset of the Gizwits OpenAPI used here."""

from __future__ import annotations

import asyncio
import json
import ssl
import time
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import APP_ID, REGIONS, REQUEST_TIMEOUT

AUTH_ERROR_CODES = frozenset({9004, 9006})
LOGIN_ERROR_CODES = frozenset({9005, 9020})


def create_ssl_context() -> ssl.SSLContext:
    """Return a TLS context the Gizwits cloud accepts.

    api.gizwits.com only completes a handshake with legacy TLS 1.2 CBC
    ciphers (e.g. AES128-SHA), which Python/OpenSSL 3.x default contexts no
    longer offer; the default handshake fails with
    ``SSLV3_ALERT_HANDSHAKE_FAILURE``. Certificate and hostname verification
    stay enabled.
    """
    context = ssl.create_default_context()
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers("DEFAULT:@SECLEVEL=2")
    return context


def async_create_session() -> aiohttp.ClientSession:
    """Create an aiohttp session compatible with the Gizwits cloud.

    Do not reuse Home Assistant's shared session: its default TLS settings
    cannot connect to api.gizwits.com.
    """
    connector = aiohttp.TCPConnector(
        ssl=create_ssl_context(),
        resolver=aiohttp.ThreadedResolver(),
    )
    return aiohttp.ClientSession(connector=connector)


class GizwitsError(Exception):
    """An error returned by the Gizwits cloud."""

    def __init__(self, code: Any = None, message: str = "", status: int | None = None) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)

    def __str__(self) -> str:
        if self.code is not None:
            return f"{self.message} (code {self.code})"
        return self.message or "unknown Gizwits error"


class GizwitsAuthError(GizwitsError):
    """Bad credentials, invalid/expired token, or a rejected login."""


class GizwitsConnectionError(GizwitsError):
    """The cloud could not be reached or gave a non-JSON answer."""


class GizwitsClient:
    """Small async client with automatic token refresh."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        region: str = "cn",
        *,
        app_id: str = APP_ID,
        base_url: str | None = None,
        timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._app_id = app_id
        self._base = (base_url or REGIONS.get(region) or REGIONS["cn"]).rstrip("/")
        self._timeout = timeout
        self._login_lock = asyncio.Lock()
        self._token: str | None = None
        self._expire_at: int | None = None
        self.uid: str | None = None

    async def async_close(self) -> None:
        """Close the HTTP session owned by this client."""
        await self._session.close()

    def _token_valid(self) -> bool:
        if not self._token:
            return False
        if self._expire_at is None:
            return True
        return self._expire_at > time.time() + 60

    async def async_login(self, *, force: bool = False) -> str:
        """Log in if needed and return the user token."""
        async with self._login_lock:
            if not force and self._token_valid() and self._token:
                return self._token
            data = await self._raw_request(
                "POST",
                "/app/login",
                json_body={"username": self._username, "password": self._password},
            )
            if not isinstance(data, dict) or not data.get("token"):
                raise GizwitsAuthError(None, "login response did not contain a token")
            self._token = str(data["token"])
            self.uid = data.get("uid")
            try:
                self._expire_at = int(data["expire_at"]) if data.get("expire_at") is not None else None
            except (TypeError, ValueError):
                self._expire_at = None
            return self._token

    async def _raw_request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        with_token: bool = False,
        token: str | None = None,
    ) -> Any:
        headers = {"X-Gizwits-Application-Id": self._app_id, "Accept": "application/json"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if with_token:
            headers["X-Gizwits-User-token"] = token or ""
        try:
            async with self._session.request(
                method,
                self._base + path,
                params=params,
                json=json_body,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=self._timeout),
            ) as response:
                status = response.status
                text = await response.text()
        except (asyncio.TimeoutError, aiohttp.ClientError) as err:
            raise GizwitsConnectionError(None, f"{type(err).__name__}: {err}") from err

        if text:
            try:
                data: Any = json.loads(text)
            except ValueError as err:
                raise GizwitsConnectionError(None, f"non-JSON response (HTTP {status})") from err
        else:
            data = {}

        code = data.get("error_code") if isinstance(data, dict) else None
        message = ""
        if isinstance(data, dict):
            message = str(data.get("error_message") or "")
            detail = data.get("detail_message")
            if detail:
                message = f"{message}: {detail}".strip(": ")
        if not message:
            message = f"HTTP {status}"

        if status == 401 or code in AUTH_ERROR_CODES:
            raise GizwitsAuthError(code if code is not None else status, message, status)
        if code in LOGIN_ERROR_CODES:
            raise GizwitsAuthError(code, message, status)
        if status >= 400 or (code not in (None, 0, "0")):
            raise GizwitsError(code, message, status)
        return data

    async def _async_request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        with_token: bool = False,
        retry_auth: bool = True,
    ) -> Any:
        token: str | None = None
        if with_token:
            token = await self.async_login()
        try:
            return await self._raw_request(
                method, path, params=params, json_body=json_body, with_token=with_token, token=token
            )
        except GizwitsAuthError:
            if not with_token or not retry_auth:
                raise
            await self.async_login(force=True)
            return await self._async_request(
                method, path, params=params, json_body=json_body, with_token=True, retry_auth=False
            )

    async def async_get_bindings(self) -> list[dict[str, Any]]:
        """Return every device bound to the account (paginated)."""
        devices: list[dict[str, Any]] = []
        skip = 0
        while True:
            data = await self._async_request(
                "GET",
                "/app/bindings",
                params={"limit": 50, "skip": skip, "show_proto_ver": 1, "show_disabled": 0},
                with_token=True,
            )
            if isinstance(data, dict):
                page = data.get("devices") or []
            elif isinstance(data, list):
                page = data
            else:
                page = []
            if not isinstance(page, list):
                break
            devices.extend(item for item in page if isinstance(item, dict))
            if len(page) < 50 or skip >= 500:
                break
            skip += len(page)
        return devices

    async def async_get_device(self, did: str) -> dict[str, Any]:
        data = await self._async_request(
            "GET", f"/app/devices/{quote(did, safe='')}", with_token=True
        )
        if not isinstance(data, dict):
            raise GizwitsError(None, "unexpected device detail response")
        return data

    async def async_get_latest(self, did: str) -> dict[str, Any]:
        """Latest known datapoint values (the official API needs only the AppID)."""
        data = await self._async_request(
            "GET", f"/app/devdata/{quote(did, safe='')}/latest", with_token=False
        )
        if not isinstance(data, dict):
            raise GizwitsError(None, "unexpected device data response")
        return data

    async def async_control(self, did: str, attrs: dict[str, Any]) -> Any:
        """Write datapoint values through the cloud."""
        return await self._async_request(
            "POST",
            f"/app/control/{quote(did, safe='')}",
            json_body={"attrs": attrs},
            with_token=True,
        )
