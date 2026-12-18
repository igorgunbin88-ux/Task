from workers import WorkerEntrypoint, wsgi
from werkzeug.security import generate_password_hash

import app as portfolio
from cloudflare_adapter import remove_r2_image, save_r2_image, serve_static


# Uploaded photos are stored in R2; static CSS files are served by Workers Assets.
portfolio.save_image = save_r2_image
portfolio.remove_image = remove_r2_image
portfolio.app.view_functions["static"] = serve_static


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

        # Flask reads its session secret before executing before_request handlers.
        portfolio.app.config["SECRET_KEY"] = str(secret_key)
        portfolio.app.config["SESSION_COOKIE_SECURE"] = True
        portfolio.ADMIN_PASSWORD_HASH = generate_password_hash(str(admin_password))

        return await wsgi.fetch(portfolio.app, request, self.env)
