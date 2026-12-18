from urllib.parse import urlsplit

from js import Headers, Object, Request, TextEncoder, Uint8Array, crypto
from pyodide.ffi import to_js
from workers import Response, WorkerEntrypoint, wsgi

import app as portfolio
from cloudflare_adapter import remove_d1_image, save_d1_image, serve_static


# Cloudflare storage adapters. Local Flask development keeps its SQLite/filesystem
# implementations; only the Worker runtime replaces them.
portfolio.save_image = save_d1_image
portfolio.remove_image = remove_d1_image
portfolio.app.view_functions["static"] = serve_static

_ADMIN_HASH_ITERATIONS = 100_000
_ADMIN_VERIFIED_HEADER = "x-worker-admin-verified"


async def _derive_admin_hash(password, secret_key):
    encoder = TextEncoder.new()
    key = await crypto.subtle.importKey(
        "raw",
        encoder.encode(str(password)),
        "PBKDF2",
        False,
        to_js(["deriveBits"]),
    )
    algorithm = to_js(
        {
            "name": "PBKDF2",
            "salt": encoder.encode("portfolio-admin-v1:" + str(secret_key)),
            "iterations": _ADMIN_HASH_ITERATIONS,
            "hash": "SHA-256",
        },
        dict_converter=Object.fromEntries,
    )
    result = await crypto.subtle.deriveBits(algorithm, key, 256)
    return bytes(Uint8Array.new(result).to_py())


async def _verify_admin_password(password, admin_password, secret_key):
    import secrets

    expected = await _derive_admin_hash(admin_password, secret_key)
    supplied = await _derive_admin_hash(password, secret_key)
    return secrets.compare_digest(expected, supplied)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        secret_key = getattr(self.env, "SECRET_KEY", None)
        admin_password = getattr(self.env, "ADMIN_PASSWORD", None)

        if not secret_key or not admin_password:
            return Response(
                "Missing Worker secrets: set SECRET_KEY and ADMIN_PASSWORD in Cloudflare.",
                status=500,
            )

        portfolio.app.config["SECRET_KEY"] = str(secret_key)
        portfolio.app.config["SESSION_COOKIE_SECURE"] = True

        # Fetch Request headers are immutable. Copy them into a mutable Headers
        # object, remove any client-supplied verification value, and create a
        # new Request from the original clone so its body remains streamable.
        headers = Headers.new(request.js_object.headers)
        headers.delete(_ADMIN_VERIFIED_HEADER)

        parsed_url = urlsplit(request.url)
        if str(request.method) == "POST" and parsed_url.path == "/admin/login":
            try:
                form = await request.clone().form_data()
                supplied_password = form.get("password") or ""
                if await _verify_admin_password(
                    str(supplied_password), str(admin_password), str(secret_key)
                ):
                    headers.set(_ADMIN_VERIFIED_HEADER, "1")
            except Exception:
                import traceback

                traceback.print_exc()
                return Response("Admin login verification failed.", status=500)

        request_options = to_js(
            {"headers": headers},
            dict_converter=Object.fromEntries,
        )
        forwarded_request = Request.new(request.js_object.clone(), request_options)
        return await wsgi.fetch(portfolio.app, forwarded_request, self.env)
