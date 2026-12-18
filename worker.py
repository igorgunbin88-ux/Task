from workers import WorkerEntrypoint, wsgi
from js import Headers, Object, Request, TextEncoder, Uint8Array, URL, crypto
from pyodide.ffi import to_js
import traceback

import app as portfolio
from cloudflare_adapter import remove_d1_image, save_d1_image, serve_static


# Uploaded photos are stored in the existing D1 database.
# CSS and other static files are served through Workers Static Assets.
portfolio.save_image = save_d1_image
portfolio.remove_image = remove_d1_image
portfolio.app.view_functions["static"] = serve_static

_ADMIN_HASH_ITERATIONS = 100_000


async def _derive_admin_hash(password, secret_key):
    encoder = TextEncoder.new()
    key = await crypto.subtle.importKey(
        "raw",
        encoder.encode(str(password)),
        "PBKDF2",
        False,
        to_js(["deriveBits"]),
    )
    algorithm = to_js({
        "name": "PBKDF2",
        "salt": encoder.encode("portfolio-admin-v1:" + str(secret_key)),
        "iterations": _ADMIN_HASH_ITERATIONS,
        "hash": "SHA-256",
    }, dict_converter=Object.fromEntries)
    result = await crypto.subtle.deriveBits(algorithm, key, 256)
    return bytes(Uint8Array.new(result).to_py())


async def _verify_admin_password(password, admin_password, secret_key):
    expected = await _derive_admin_hash(admin_password, secret_key)
    supplied = await _derive_admin_hash(password, secret_key)
    import secrets
    return secrets.compare_digest(expected, supplied)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        secret_key = getattr(self.env, "SECRET_KEY", None)
        admin_password = getattr(self.env, "ADMIN_PASSWORD", None)

        if not secret_key or not admin_password:
            from workers import Response
            return Response(
                "Missing Worker secrets: set SECRET_KEY and ADMIN_PASSWORD in Cloudflare.",
                status=500,
            )

        portfolio.app.config["SECRET_KEY"] = str(secret_key)
        portfolio.app.config["SESSION_COOKIE_SECURE"] = True

        # Never trust a client-supplied verification header.
        incoming_headers = {
            name: value
            for name, value in dict(request.headers).items()
            if name.lower() != "x-worker-admin-verified"
        }
        headers = Headers.new(incoming_headers.items())

        url = URL.new(request.url)
        if request.method == "POST" and url.pathname == "/admin/login":
            try:
                form = await request.clone().form_data()
                supplied_password = form.get("password") or ""
                if await _verify_admin_password(
                    str(supplied_password), str(admin_password), str(secret_key)
                ):
                    headers.set("X-Worker-Admin-Verified", "1")
            except Exception as error:
                traceback.print_exc()
                from workers import Response
                return Response(
                    f"Admin login verification failed: {type(error).__name__}",
                    status=500,
                )

        request_options = {
            "method": request.method,
            "headers": headers,
        }
        if request.method not in ("GET", "HEAD"):
            request_options["body"] = await request.clone().array_buffer()

        try:
            request = Request.new(
                request.url,
                to_js(request_options, dict_converter=Object.fromEntries),
            )
            return await wsgi.fetch(portfolio.app, request, self.env)
        except Exception as error:
            traceback.print_exc()
            from workers import Response
            return Response(
                f"Worker request handling failed: {type(error).__name__}",
                status=500,
            )
