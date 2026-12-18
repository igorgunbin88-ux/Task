import base64
import mimetypes
import secrets
from pathlib import Path

from flask import Response, abort, request, send_from_directory
from pyodide.ffi import run_sync


class D1Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class D1Cursor:
    def __init__(self, rows=None):
        self.rows = [row if isinstance(row, D1Row) else D1Row(row) for row in (rows or [])]
        self.position = 0

    def fetchone(self):
        if self.position >= len(self.rows):
            return None
        row = self.rows[self.position]
        self.position += 1
        return row

    def fetchall(self):
        rows = self.rows[self.position:]
        self.position = len(self.rows)
        return rows


def _to_python(value):
    if hasattr(value, "to_py"):
        return value.to_py()
    return value


class D1Connection:
    """Small sqlite3-like adapter for the SQL used by this Flask project."""

    def __init__(self, database):
        self.database = database
        self.row_factory = None

    def execute(self, sql, parameters=()):
        normalized = sql.strip().upper()
        if normalized.startswith("PRAGMA FOREIGN_KEYS"):
            return D1Cursor()

        statement = self.database.prepare(sql)
        if parameters:
            statement = statement.bind(*parameters)

        command = normalized.split(None, 1)[0] if normalized else ""
        if command in {"SELECT", "WITH", "EXPLAIN"}:
            result = _to_python(run_sync(statement.all()))
            rows = result.get("results", []) if isinstance(result, dict) else []
            return D1Cursor(rows)

        run_sync(statement.run())
        return D1Cursor()

    def executemany(self, sql, parameter_sets):
        cursor = D1Cursor()
        for parameters in parameter_sets:
            cursor = self.execute(sql, parameters)
        return cursor

    def executescript(self, script):
        cursor = D1Cursor()
        for statement in script.split(";"):
            if statement.strip():
                cursor = self.execute(statement)
        return cursor

    def commit(self):
        return None

    def close(self):
        return None


def save_d1_image(file_storage):
    """Store a small photo in D1 as base64; each D1 row must stay below 2 MB."""
    if not file_storage or not file_storage.filename:
        return None

    original_name = file_storage.filename.rsplit(".", 1)
    if len(original_name) != 2:
        raise ValueError("Поддерживаются только JPG, PNG и WebP.")

    extension = original_name[1].lower()
    content_types = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
    }
    if extension not in content_types:
        raise ValueError("Поддерживаются только JPG, PNG и WebP.")

    file_storage.stream.seek(0, 2)
    file_size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    # Base64 expands the data by about one third. This cap leaves room
    # below D1's 2,000,000-byte maximum row size.
    if file_size > 1_200_000:
        raise ValueError(
            "Для Cloudflare D1 изображение должно быть не больше 1,2 МБ. "
            "Уменьши его и попробуй снова."
        )

    data = file_storage.stream.read()
    signatures = {
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "jpeg": data.startswith(b"\xff\xd8\xff"),
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    }
    if not signatures[extension]:
        raise ValueError("Содержимое файла не соответствует формату изображения.")

    filename = f"{secrets.token_hex(12)}.{extension}"
    encoded = base64.b64encode(data).decode("ascii")
    from flask import g

    g.db.execute(
        "INSERT INTO media_files (filename, content_type, data_base64) VALUES (?, ?, ?)",
        (filename, content_types[extension], encoded),
    )
    g.db.commit()
    return filename


def remove_d1_image(filename):
    if not filename:
        return
    safe_name = Path(filename).name
    from flask import g

    g.db.execute("DELETE FROM media_files WHERE filename = ?", (safe_name,))
    g.db.commit()


def serve_static(filename):
    env = request.environ.get("workers.env")
    if env is None:
        return send_from_directory(Path(__file__).resolve().parent / "static", filename)

    if filename.startswith("uploads/"):
        key = Path(filename).name
        from flask import g

        row = g.db.execute(
            "SELECT content_type, data_base64 FROM media_files WHERE filename = ?",
            (key,),
        ).fetchone()
        if row is None:
            abort(404)

        body = base64.b64decode(row["data_base64"])
        return Response(
            body,
            content_type=row["content_type"],
            headers={"Cache-Control": "public, max-age=3600"},
        )

    asset = run_sync(env.ASSETS.fetch(f"https://assets.local/{filename}"))
    if asset.status == 404:
        abort(404)
    body = run_sync(asset.bytes())
    return Response(
        body,
        status=asset.status,
        content_type=asset.headers.get("content-type") or mimetypes.guess_type(filename)[0] or "application/octet-stream",
    )
