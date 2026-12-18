import mimetypes
import secrets
from pathlib import Path

from flask import Response, abort, request, send_from_directory
from pyodide.ffi import run_sync
from js import Uint8Array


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


def save_r2_image(file_storage):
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
    if file_size > 8 * 1024 * 1024:
        raise ValueError("Размер одного изображения не должен превышать 8 МБ.")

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
    env = request.environ["workers.env"]
    run_sync(env.UPLOADS.put(
        filename,
        data,
        {"httpMetadata": {"contentType": content_types[extension]}},
    ))
    return filename


def remove_r2_image(filename):
    if not filename:
        return
    safe_name = Path(filename).name
    env = request.environ.get("workers.env")
    if env is not None:
        run_sync(env.UPLOADS.delete(safe_name))


def serve_static(filename):
    env = request.environ.get("workers.env")
    if env is None:
        return send_from_directory(Path(__file__).resolve().parent / "static", filename)

    if filename.startswith("uploads/"):
        key = Path(filename).name
        obj = run_sync(env.UPLOADS.get(key))
        if obj is None:
            abort(404)
        array_buffer = run_sync(obj.arrayBuffer())
        body = bytes(Uint8Array.new(array_buffer).to_py())
        content_type = obj.httpMetadata.contentType or mimetypes.guess_type(key)[0] or "application/octet-stream"
        return Response(
            body,
            content_type=content_type,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    asset = run_sync(env.ASSETS.fetch(f"https://assets.local/{filename}"))
    if asset.status == 404:
        abort(404)
    body = run_sync(asset.bytes())
    return Response(
        body,
        status=asset.status,
        content_type=asset.headers.get("content-type") or "application/octet-stream",
    )
