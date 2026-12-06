"""Vercel Python Serverless Function entrypoint with rewrite path restoration."""

from urllib.parse import parse_qs, urlencode

from src.api.main import app as fastapi_app


class VercelPathFixMiddleware:
    """Restores the original /api/* or /docs path when rewritten to /api/index.py."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            qs = scope.get("query_string", b"").decode("utf-8")
            params = parse_qs(qs, keep_blank_values=True)
            if "__vpath" in params:
                vpath = params.pop("__vpath")[0].lstrip("/")
                if vpath in ("docs", "openapi.json", "redoc"):
                    scope["path"] = f"/{vpath}"
                else:
                    scope["path"] = f"/api/{vpath}"
                scope["raw_path"] = scope["path"].encode("utf-8")
                scope["query_string"] = urlencode(params, doseq=True).encode("utf-8")
        await self.app(scope, receive, send)


app = VercelPathFixMiddleware(fastapi_app)
