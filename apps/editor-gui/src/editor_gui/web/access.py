"""Browser access shared by the editor interfaces."""

import asyncio
import html
import ipaddress
import secrets
import time
from typing import Any
from urllib.parse import urlsplit
from weakref import WeakValueDictionary

from starlette.requests import ClientDisconnect, HTTPConnection, Request
from starlette.responses import (
    HTMLResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.types import Message
from starlette.websockets import WebSocket

from editor_gui.strings import S
from xknxeditor.app.integrations.home_assistant.host_link import PROTOCOL, HostLink

_COOKIE = "xknx_web_session"
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_MAX_UPLOAD = 2 * 1024**3
# All browsers behind one proxy, or in one large IPv6 network (/48), together may enter as many wrong
# passwords as ten of them alone (see _LOGIN_ATTEMPTS), and so many attempts run at once that these
# are through in ten seconds.
_GROUP_ATTEMPTS = 100
_GROUP_PARALLEL = 10
# A wrong password costs this many seconds, one attempt after the other from one address (not in
# parallel). This many wrong ones from it within the lockout time refuse it until that passed. An
# IPv6 network counts as one address.
_LOGIN_DELAY = 1.0
_LOGIN_ATTEMPTS = 10
_LOGIN_LOCKOUT = 300.0
# The sign-in form holds one password. It is read before the sign-in is checked, so anyone can send it.
_MAX_LOGIN_FORM = 16 * 1024
# The pages may only be shown in a frame of their own origin (a proxy's panel, e.g. Home
# Assistant's), not by another site that could make a user click in them unknowingly.
_FRAMING = {
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": "frame-ancestors 'self'",
}


class WebAccess:
    host_link: HostLink
    theme: dict[str, Any]

    def __init__(
        self, password: str | None, local_only: bool, proxy_ips: frozenset[str] | None
    ) -> None:
        self._password = password
        self._local_only = local_only
        self._proxy_ips = proxy_ips
        self._signed_in: set[str] = set()
        # Wrong passwords: when, by the browser's address (see _login_network) and by the group it
        # belongs to (see _login_group). Attempts from one address wait for each other, those of one
        # group for a free place (a queue is gone once nobody waits in it).
        self._login_queues: WeakValueDictionary[str, asyncio.Lock] = (
            WeakValueDictionary()
        )
        self._group_places: WeakValueDictionary[str, asyncio.Semaphore] = (
            WeakValueDictionary()
        )
        self._failed_logins: dict[str, list[float]] = {}
        self._failed_by_group: dict[str, list[float]] = {}
        self._failed_cleared = 0.0

    def _host_allowed(self, connection: HTTPConnection) -> bool:
        """Which connections to answer. With ``proxy_ips`` set, only those from the proxy in front
        (its real transport peer); otherwise, when ``local_only``, only requests made to ``localhost``."""
        if self._proxy_ips is not None:
            peer = connection.client.host if connection.client else None
            if peer not in self._proxy_ips:
                return False
        if not self._local_only:
            return True
        host = connection.headers.get("host", "")
        return (urlsplit(f"//{host}").hostname or "") in _LOCAL_HOSTS

    def _authorized(self, connection: HTTPConnection) -> bool:
        if not self._host_allowed(connection):
            return False
        if self._password is None:
            return True
        session = connection.cookies.get(_COOKIE)
        return session is not None and session in self._signed_in

    @property
    def sign_in(self) -> bool:
        """Whether browsers sign in with a password."""
        return self._password is not None

    @staticmethod
    def _same_origin(connection: HTTPConnection) -> bool:
        """A browser request from this server's own page (not from another site)."""
        origin = connection.headers.get("origin")
        if origin is None:
            return True
        host = connection.headers.get("x-forwarded-host") or connection.headers.get(
            "host", ""
        )
        return urlsplit(origin).netloc == host.split(",")[0].strip()

    def _with_session(
        self, request: Request, response: Response, session: str
    ) -> Response:
        secure = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto") == "https"
        )
        response.set_cookie(
            _COOKIE,
            session,
            httponly=True,
            samesite="strict",
            secure=secure,
            max_age=30 * 24 * 3600,
        )
        return response

    def _login_address(self, request: Request, peer: str) -> str:
        """The address wrong passwords count for: the peer's. With ``proxy_ips`` the peer is the
        proxy in front, and it is the browser's, which the proxy has to add itself as the last
        address of ``X-Forwarded-For`` (the ones before it come from the browser)."""
        if self._proxy_ips is None:
            return peer
        forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
        try:
            return str(ipaddress.ip_address(forwarded.rpartition(",")[2].strip()))
        except ValueError:
            return peer

    def _login_group(self, address: str, peer: str) -> str:
        """Who shares the larger limit with the browser at ``address``: everyone behind the proxy
        ``peer``, or without a proxy the IPv6 network (/48) the address is in, as one line can come
        with many of the networks that count alone."""
        if self._proxy_ips is not None:
            return peer
        return _login_network(address, 48)

    def _locked_out(self, network: str, group: str) -> bool:
        """Whether too many wrong passwords came from ``network``, or from its ``group``, within the
        lockout time."""
        since = time.monotonic() - _LOGIN_LOCKOUT

        def recent(failures: dict[str, list[float]], sender: str) -> int:
            return sum(t > since for t in failures.get(sender, []))

        return (
            recent(self._failed_logins, network) >= _LOGIN_ATTEMPTS
            or recent(self._failed_by_group, group) >= _GROUP_ATTEMPTS
        )

    def _forget_old_failures(self) -> None:
        """Remove the wrong passwords from before the lockout time, once per lockout time."""
        now = time.monotonic()
        if now - self._failed_cleared < _LOGIN_LOCKOUT:
            return
        self._failed_cleared = now
        for failures in (self._failed_logins, self._failed_by_group):
            for sender, failed in list(failures.items()):
                recent = [t for t in failed if t > now - _LOGIN_LOCKOUT]
                if recent:
                    failures[sender] = recent
                else:
                    del failures[sender]

    async def _login(self, request: Request) -> Response:
        # Another site's request, or one without a password to check, is no wrong password.
        if (
            not self._host_allowed(request)
            or self._password is None
            or not self._same_origin(request)
        ):
            return PlainTextResponse("Forbidden", status_code=403)
        body = b""
        try:
            async for chunk in request.stream():
                body += chunk
                if len(body) > _MAX_LOGIN_FORM:
                    return PlainTextResponse("Form too large", status_code=413)
        except ClientDisconnect:
            return PlainTextResponse("Sign-in broken off", status_code=400)

        async def read() -> Message:
            return {"type": "http.request", "body": body, "more_body": False}

        form = await Request(request.scope, read).form()
        given = str(form.get("password", "")).encode("utf-8")
        expected = self._password.encode("utf-8")
        peer = request.client.host if request.client else ""
        address = self._login_address(request, peer)
        network, group = _login_network(address), self._login_group(address, peer)
        self._forget_old_failures()
        if self._locked_out(network, group):
            return _login_page(self.theme, error=True, locked=True)
        queue = self._login_queues.setdefault(network, asyncio.Lock())
        places = self._group_places.setdefault(
            group, asyncio.Semaphore(_GROUP_PARALLEL)
        )
        # First the address's own queue: one browser never takes more than one place.
        async with queue, places:
            # The attempts before this one may have locked the address or its group meanwhile.
            if self._locked_out(network, group):
                return _login_page(self.theme, error=True, locked=True)
            if not secrets.compare_digest(given, expected):
                now = time.monotonic()
                self._failed_logins.setdefault(network, []).append(now)
                self._failed_by_group.setdefault(group, []).append(now)
                await asyncio.sleep(_LOGIN_DELAY)
                return _login_page(self.theme, error=True)
            # The group's count stays: it is not this browser's alone.
            self._failed_logins.pop(network, None)
        session = secrets.token_urlsafe(32)
        self._signed_in.add(session)
        return self._with_session(
            request, RedirectResponse("./", status_code=303), session
        )

    async def _host_socket(self, socket: WebSocket) -> None:
        """The integration that started the editor (see :mod:`xknxeditor.app.integrations.home_assistant.host_link`). It signs
        in like its proxy; other programs and browsers are not let in."""
        from editor_gui import host
        from xknxeditor.app import __version__
        from xknxeditor.proj.core.xknxproject_formats import (
            SUPPORTED_VERSIONS,
        )

        if (
            not host.home_assistant()
            # Without a password (or with a proxy that signs users in) nobody can sign in here.
            or not self.sign_in
            or not self._authorized(socket)
            or socket.headers.get("origin") is not None
        ):
            await socket.close(code=4403)
            return
        await socket.accept()
        await self.host_link.serve(
            socket,
            {
                "type": "hello",
                "protocol": PROTOCOL,
                "editor": __version__,
                "xknxproject_versions": list(SUPPORTED_VERSIONS),
            },
        )


def _login_network(address: str, prefix: int = 64) -> str:
    """Whose sign-in attempts count together and wait for each other: an IPv4 address, or an IPv6
    network (/64), as one computer can use any address of it. ``prefix``: another network size."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 4 or ip.ipv4_mapped is not None:
        return address
    return ip.packed[: prefix // 8].hex()


def _login_page(
    theme: dict[str, Any], *, error: bool, locked: bool = False
) -> HTMLResponse:
    """The sign-in form (the password for the web access), in the app's look."""
    colours = {
        "bg": "#f0f0f0",
        "panel": "#ffffff",
        "text": "#1e1e1e",
        "muted": "#6e6e6e",
        "frame": "#ffffff",
        "border": "#c8c8c8",
        "button": "#e1e1e1",
        "button_hovered": "#d0e4f7",
        **{k: v for k, v in theme.items() if isinstance(v, str)},
    }
    size = theme.get("font_px", 15)
    title = html.escape(S.APP_TITLE)
    wrong = S.WEB_LOGIN_LOCKED if locked else S.WEB_LOGIN_WRONG
    notice = f'<p class="error">{html.escape(wrong)}</p>' if error else ""
    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="icon" type="image/png" href="favicon.png">
<style>
  @font-face {{ font-family: "XKNX"; src: url("font.ttf") format("truetype"); }}
  body {{ font: {size}px "XKNX", system-ui, sans-serif; display: grid; place-items: center;
         min-height: 100vh; margin: 0; background: {colours["bg"]}; color: {colours["text"]}; }}
  form {{ display: grid; gap: 8px; width: min(380px, 90vw); background: {colours["panel"]};
          border: 1px solid {colours["border"]}; padding: 16px 18px; }}
  h1 {{ font-size: 1.35em; margin: 0 0 4px; }}
  p {{ margin: 0; }}
  .hint, label {{ color: {colours["muted"]}; }}
  .error {{ color: #c0392b; }}
  input {{ font: inherit; color: inherit; background: {colours["frame"]};
           border: 1px solid {colours["border"]}; padding: 4px 6px; }}
  button {{ font: inherit; color: inherit; background: {colours["button"]};
            border: 1px solid {colours["border"]}; padding: 4px 16px; justify-self: start;
            min-width: 90px; }}
  button:hover {{ background: {colours["button_hovered"]}; }}
</style></head>
<body><form method="post" action="login">
  <h1>{title}</h1>
  <p class="hint">{html.escape(S.WEB_LOGIN_HINT)}</p>
  {notice}
  <label for="password">{html.escape(S.WEB_LOGIN_PASSWORD)}</label>
  <input id="password" name="password" type="password" autocomplete="current-password" autofocus>
  <button type="submit">{html.escape(S.WEB_LOGIN_BUTTON)}</button>
</form></body></html>"""
    return HTMLResponse(
        page, status_code=(429 if locked else 401) if error else 200, headers=_FRAMING
    )
