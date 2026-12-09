"""Bounded admission and response headers for the local and hosted API."""

from collections import deque
from hashlib import sha256
from hmac import compare_digest
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from .frontend import frontend_path


class ApiSecurity:
    def __init__(self, app, *, token, requests_per_minute, chat_per_minute, serve_frontend=False, public_demo=False):
        self.app = app
        self.serve_frontend = serve_frontend
        self.public_demo = public_demo
        self.secret = sha256(token.encode()).digest() if token else None
        self.requests = deque()
        self.chat = deque()
        self.limit = requests_per_minute
        self.chat_limit = chat_per_minute
        self.lock = Lock()

    def admit(self, is_chat):
        with self.lock:
            now = monotonic()
            for queue in (self.requests, self.chat):
                while queue and now - queue[0] >= 60:
                    queue.popleft()
            if len(self.requests) >= self.limit or (is_chat and len(self.chat) >= self.chat_limit):
                return False
            self.requests.append(now)
            if is_chat:
                self.chat.append(now)
            return True

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def secured_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["cache-control"] = "no-store"
                headers["x-content-type-options"] = "nosniff"
                headers["referrer-policy"] = "no-referrer"
            await send(message)

        async def reject(status, code, message, headers=None):
            response = JSONResponse({"error": {"code": code, "message": message, "details": {}}},
                                    status_code=status, headers=headers)
            await response(scope, receive, secured_send)

        path, method = scope["path"], scope["method"]
        public_frontend = self.serve_frontend and method in {"GET", "HEAD"} and frontend_path(path)
        if (self.secret is not None or self.public_demo) and path != "/api/v1/health/live" and not public_frontend:
            headers = Headers(scope=scope)
            if self.public_demo:
                origin = headers.get("origin")
                try:
                    parsed = urlsplit(origin) if origin is not None else None
                    allowed = (parsed is None or (parsed.scheme == "https"
                               and parsed.netloc.casefold() == headers.get("host", "").casefold()
                               and not (parsed.path or parsed.query or parsed.fragment)))
                except ValueError:
                    allowed = False
                if not allowed:
                    return await reject(403, "origin_not_allowed", "The demo API accepts same-origin browser requests only.")
            else:
                supplied = headers.get("authorization", "")
                scheme, _, credential = supplied.partition(" ")
                if (scheme.casefold() != "bearer" or len(credential) > 200
                        or not compare_digest(sha256(credential.encode()).digest(), self.secret)):
                    return await reject(401, "authorization_required", "A valid workspace access token is required.",
                                        {"WWW-Authenticate": "Bearer"})
            if not self.admit(method == "POST" and path == "/api/v1/chat"):
                return await reject(429, "rate_limited", "Workspace request limit reached. Retry in one minute.",
                                    {"Retry-After": "60"})

        if method == "POST":
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > 16384:
                    return await reject(413, "body_too_large", "Request bodies are limited to 16 KiB.")
                if not message.get("more_body"):
                    break

            async def replay():
                if body is None:
                    return await receive()
                return consume()

            def consume():
                nonlocal body
                message = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return message

            return await self.app(scope, replay, secured_send)
        return await self.app(scope, receive, secured_send)
