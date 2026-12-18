import os
import secrets
import sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
DB_PATH = INSTANCE_DIR / "portfolio.sqlite3"

load_dotenv(BASE_DIR / ".env")
SECRET_KEY = os.getenv("SECRET_KEY")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

app = Flask(__name__)
app.config.update(
    SECRET_KEY=SECRET_KEY or "worker-secret-is-set-before-each-request",
    MAX_CONTENT_LENGTH=70 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
)
ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD) if ADMIN_PASSWORD else ""
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def get_db():
    if "db" not in g:
        worker_env = request.environ.get("workers.env")
        if worker_env is not None:
            from cloudflare_adapter import D1Connection
            g.db = D1Connection(worker_env.DB)
        else:
            g.db = sqlite3.connect(DB_PATH)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(db=None):
    owns_connection = db is None
    if owns_connection:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            tagline TEXT NOT NULL,
            about_short TEXT NOT NULL,
            about_full TEXT NOT NULL,
            city TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            telegram TEXT NOT NULL DEFAULT '',
            avatar TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS hobbies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            subtitle TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            cover_image TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_published INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS gallery (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hobby_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            caption TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (hobby_id) REFERENCES hobbies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS media_files (
            filename TEXT PRIMARY KEY,
            content_type TEXT NOT NULL,
            data_base64 TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    profile = db.execute("SELECT id FROM profile WHERE id = 1").fetchone()
    if profile is None:
        db.execute(
            """INSERT INTO profile
            (id, name, role, tagline, about_short, about_full, city, email, telegram, avatar)
            VALUES (1, ?, ?, ?, ?, ?, '', '', '', '')""",
            (
                "Игорь",
                "Студент · начинающий frontend-разработчик",
                "Изучаю технологии, создаю проекты и превращаю идеи в работающие вещи.",
                "Я изучаю веб-разработку и постепенно собираю собственное портфолио. Мне нравится не только разбираться в технологиях, но и доводить идеи до работающего результата.",
                "Это личная страница-портфолио. Здесь можно узнать обо мне, посмотреть мои интересы и найти направления, которыми я занимаюсь в свободное время.",
            ),
        )

    hobby_count = db.execute("SELECT COUNT(*) AS count FROM hobbies").fetchone()["count"]
    if hobby_count == 0:
        initial_hobbies = [
            (
                "Веб-разработка",
                "frontend",
                "Интерфейсы, сайты и пользовательский опыт",
                "Мне интересно создавать сайты, продумывать их структуру и делать интерфейсы удобными. Особенно нравится видеть, как из HTML, CSS и JavaScript получается цельный работающий продукт.",
                "Веб-разработка объединяет логику и визуальную часть. Я изучаю, как устроены страницы, компоненты, адаптивная вёрстка и взаимодействие пользователя с интерфейсом.\n\nВ этом разделе можно разместить скриншоты сайтов, макеты, небольшие эксперименты и описания реализованных функций. По мере развития навыков сюда будут добавляться новые работы и выводы.",
                1,
            ),
            (
                "Программирование",
                "programming",
                "Python, логика и работа с данными",
                "Нравится разбираться, как программа решает задачу, и постепенно собирать отдельные функции в полноценное приложение.",
                "Программирование для меня — это способ превращать задачу в понятную последовательность действий. Сейчас я уделяю внимание Python, изучаю основы backend-разработки и учусь связывать отдельные части проекта в единую систему.\n\nЗдесь можно рассказывать об учебных задачах, небольших инструментах, экспериментах с Django и других проектах, в которых важны логика и аккуратная реализация.",
                2,
            ),
            (
                "Разработка игр",
                "gamedev",
                "Механики, уровни и игровые идеи",
                "Интересно придумывать игровые механики и проверять, как идея ощущается в настоящей игре.",
                "Разработка игр интересна тем, что здесь соединяются программирование, дизайн, звук и интерактивность. Даже небольшая игра требует продумать правила, управление, обратную связь и то, что будет мотивировать игрока продолжать.\n\nВ этом разделе можно собирать прототипы, концепты, скриншоты и заметки о том, что получилось и что ещё предстоит улучшить.",
                3,
            ),
            (
                "Видеоигры",
                "gaming",
                "Игровые миры, атмосфера и механики",
                "Видеоигры — возможность исследовать необычные миры, истории и игровые системы.",
                "Мне интересны видеоигры не только как развлечение, но и как результат работы большой команды. Можно изучать дизайн уровней, баланс, сюжетную подачу, интерфейсы и то, как игра направляет внимание игрока.\n\nНа этой странице можно разместить любимые жанры, впечатления от отдельных проектов, личные подборки и скриншоты игровых моментов.",
                4,
            ),
            (
                "Minecraft и ролевые проекты",
                "minecraft-rp",
                "Персонажи, истории и игровые сообщества",
                "Создание персонажей и участие в ролевых мирах, где важны история и взаимодействие игроков.",
                "Ролевые проекты позволяют взглянуть на игру с другой стороны: придумать персонажа, определить его характер, цели и ограничения, а затем развивать историю вместе с другими участниками.\n\nMinecraft особенно интересен как пространство для собственных правил, построек и сообществ. Здесь можно публиковать персонажей, описания проектов, постройки и другие материалы, связанные с игровыми мирами.",
                5,
            ),
            (
                "Warhammer 40,000",
                "warhammer",
                "Фантастическая вселенная и её лор",
                "Мрачная научная фантастика, фракции, история и масштабный вымышленный мир.",
                "Вселенная Warhammer 40,000 привлекает масштабом, атмосферой и большим количеством взаимосвязанных историй. В ней можно изучать историю фракций, персонажей, событий и то, как отдельные сюжеты складываются в общую картину.\n\nВ этом разделе можно собирать заметки о лоре, любимых сюжетных линиях, книгах, играх и визуальных материалах. Тексты стоит дополнять собственными впечатлениями и ссылками на источники.",
                6,
            ),
            (
                "Головоломки и интернет-загадки",
                "puzzles",
                "Поиск закономерностей и решение задач",
                "Люблю разбирать необычные загадки, искать скрытые подсказки и проверять гипотезы.",
                "Головоломки интересны тем, что редко дают готовый ответ. Нужно внимательно наблюдать, сопоставлять детали, проверять гипотезы и не пропускать мелочи.\n\nСюда можно добавлять собственные решения задач, разборы загадок, интересные находки и заметки о том, какие способы поиска ответа оказались полезными.",
                7,
            ),
        ]
        db.executemany(
            """INSERT INTO hobbies
            (title, slug, subtitle, description, body, sort_order, is_published)
            VALUES (?, ?, ?, ?, ?, ?, 1)""",
            initial_hobbies,
        )

    db.commit()
    if owns_connection:
        db.close()


def slugify(value):
    transliteration = {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e",
        "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
        "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
        "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
        "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "",
        "э": "e", "ю": "yu", "я": "ya",
    }
    result = []
    for char in value.lower():
        if char in transliteration:
            result.append(transliteration[char])
        elif char.isascii() and char.isalnum():
            result.append(char)
        elif char in {" ", "-", "_"}:
            result.append("-")
    slug = "".join(result).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or secrets.token_hex(4)


def save_image(file_storage):
    from PIL import Image, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = 20_000_000
    if not file_storage or not file_storage.filename:
        return None
    original_name = file_storage.filename.rsplit(".", 1)
    if len(original_name) != 2 or original_name[1].lower() not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Поддерживаются только JPG, PNG и WebP.")
    file_storage.stream.seek(0, os.SEEK_END)
    file_size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    if file_size > 8 * 1024 * 1024:
        raise ValueError("Размер одного изображения не должен превышать 8 МБ.")

    filename = f"{secrets.token_hex(12)}.webp"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / filename
    try:
        image = Image.open(file_storage.stream)
        if image.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError("Файл не является поддерживаемым изображением.")
        image.load()
        image.thumbnail((1800, 1800))
        if image.mode not in {"RGB", "RGBA"}:
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
        image.save(destination, "WEBP", quality=84, method=6)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        destination.unlink(missing_ok=True)
        raise ValueError("Не удалось прочитать изображение. Проверь файл и попробуй ещё раз.")
    return filename


def remove_image(filename):
    if not filename:
        return
    safe_name = Path(filename).name
    (UPLOAD_DIR / safe_name).unlink(missing_ok=True)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def initialize_cloudflare_database():
    if request.environ.get("workers.env") is not None and not app.config.get("D1_INITIALIZED"):
        init_db(get_db())
        app.config["D1_INITIALIZED"] = True


@app.before_request
def protect_admin_posts():
    if request.method == "POST":
        expected = session.get("csrf_token", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not secrets.compare_digest(expected, supplied):
            abort(400, description="Сессия формы устарела. Обнови страницу и повтори действие.")


@app.context_processor
def inject_template_helpers():
    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    return {"csrf_token": csrf_token, "current_year": datetime.now().year}


def get_profile():
    return get_db().execute("SELECT * FROM profile WHERE id = 1").fetchone()


def get_hobbies(published_only=True):
    query = "SELECT * FROM hobbies"
    if published_only:
        query += " WHERE is_published = 1"
    query += " ORDER BY sort_order ASC, id ASC"
    return get_db().execute(query).fetchall()


def get_hobby_gallery(hobby_id):
    return get_db().execute(
        "SELECT * FROM gallery WHERE hobby_id = ? ORDER BY id DESC", (hobby_id,)
    ).fetchall()


@app.route("/")
def home():
    hobbies = get_hobbies()[:4]
    return render_template("home.html", profile=get_profile(), hobbies=hobbies)


@app.route("/about")
def about():
    return render_template("about.html", profile=get_profile())


@app.route("/hobbies")
def hobbies_page():
    return render_template("hobbies.html", profile=get_profile(), hobbies=get_hobbies())


@app.route("/hobby/<slug>")
def hobby_detail(slug):
    hobby = get_db().execute(
        "SELECT * FROM hobbies WHERE slug = ? AND is_published = 1", (slug,)
    ).fetchone()
    if hobby is None:
        abort(404)
    return render_template(
        "hobby.html",
        profile=get_profile(),
        hobby=hobby,
        gallery=get_hobby_gallery(hobby["id"]),
    )


@app.route("/contacts")
def contacts():
    return render_template("contacts.html", profile=get_profile())


@app.route("/game")
def game():
    return render_template("game.html", profile=get_profile())


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if request.environ.get("workers.env") is not None:
            password_is_valid = (
                request.environ.get("HTTP_X_WORKER_ADMIN_VERIFIED") == "1"
            )
        else:
            password_is_valid = check_password_hash(ADMIN_PASSWORD_HASH, password)

        if password_is_valid:
            session.clear()
            session["is_admin"] = True
            session["csrf_token"] = secrets.token_urlsafe(32)
            session.permanent = True
            flash("Вход выполнен.", "success")
            return redirect(url_for("admin_dashboard"))
        flash("Неверный пароль.", "error")
    return render_template("admin/login.html", profile=get_profile())


@app.post("/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    flash("Ты вышел из панели управления.", "success")
    return redirect(url_for("home"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    hobbies = get_hobbies(published_only=False)
    gallery_count = db.execute("SELECT COUNT(*) AS count FROM gallery").fetchone()["count"]
    return render_template(
        "admin/dashboard.html",
        profile=get_profile(),
        hobbies=hobbies,
        gallery_count=gallery_count,
        published_count=sum(item["is_published"] for item in hobbies),
    )


@app.route("/admin/profile", methods=["GET", "POST"])
@admin_required
def admin_profile():
    db = get_db()
    profile = get_profile()
    if request.method == "POST":
        fields = {
            "name": request.form.get("name", "").strip(),
            "role": request.form.get("role", "").strip(),
            "tagline": request.form.get("tagline", "").strip(),
            "about_short": request.form.get("about_short", "").strip(),
            "about_full": request.form.get("about_full", "").strip(),
            "city": request.form.get("city", "").strip(),
            "email": request.form.get("email", "").strip(),
            "telegram": request.form.get("telegram", "").strip(),
        }
        if not fields["name"] or not fields["role"]:
            flash("Имя и краткое описание должны быть заполнены.", "error")
            return render_template("admin/profile.html", profile=profile)
        avatar = profile["avatar"]
        try:
            uploaded = save_image(request.files.get("avatar"))
            if uploaded:
                remove_image(avatar)
                avatar = uploaded
        except ValueError as error:
            flash(str(error), "error")
            return render_template("admin/profile.html", profile=profile)

        db.execute(
            """UPDATE profile SET name = ?, role = ?, tagline = ?, about_short = ?,
            about_full = ?, city = ?, email = ?, telegram = ?, avatar = ? WHERE id = 1""",
            (
                fields["name"], fields["role"], fields["tagline"],
                fields["about_short"], fields["about_full"], fields["city"],
                fields["email"], fields["telegram"], avatar,
            ),
        )
        db.commit()
        flash("Информация профиля обновлена.", "success")
        return redirect(url_for("admin_profile"))
    return render_template("admin/profile.html", profile=profile)


def unique_slug(title, existing_id=None):
    base_slug = slugify(title)
    slug = base_slug
    suffix = 2
    db = get_db()
    while True:
        row = db.execute("SELECT id FROM hobbies WHERE slug = ?", (slug,)).fetchone()
        if row is None or (existing_id is not None and row["id"] == existing_id):
            return slug
        slug = f"{base_slug}-{suffix}"
        suffix += 1


@app.route("/admin/hobbies/new", methods=["GET", "POST"])
@admin_required
def admin_hobby_new():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            flash("Укажи название страницы.", "error")
            return render_template("admin/hobby_form.html", profile=get_profile(), hobby=None)
        try:
            cover = save_image(request.files.get("cover_image")) or ""
        except ValueError as error:
            flash(str(error), "error")
            return render_template("admin/hobby_form.html", profile=get_profile(), hobby=None)
        db = get_db()
        db.execute(
            """INSERT INTO hobbies
            (title, slug, subtitle, description, body, cover_image, sort_order, is_published)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                title,
                unique_slug(title),
                request.form.get("subtitle", "").strip(),
                request.form.get("description", "").strip(),
                request.form.get("body", "").strip(),
                cover,
                int(request.form.get("sort_order", "0") or 0),
                1 if request.form.get("is_published") == "on" else 0,
            ),
        )
        db.commit()
        flash("Страница увлечения создана.", "success")
        return redirect(url_for("admin_dashboard"))
    return render_template("admin/hobby_form.html", profile=get_profile(), hobby=None)


@app.route("/admin/hobbies/<int:hobby_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_hobby_edit(hobby_id):
    db = get_db()
    hobby = db.execute("SELECT * FROM hobbies WHERE id = ?", (hobby_id,)).fetchone()
    if hobby is None:
        abort(404)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            flash("Укажи название страницы.", "error")
            return render_template("admin/hobby_form.html", profile=get_profile(), hobby=hobby)
        cover = hobby["cover_image"]
        try:
            uploaded = save_image(request.files.get("cover_image"))
            if uploaded:
                remove_image(cover)
                cover = uploaded
        except ValueError as error:
            flash(str(error), "error")
            return render_template("admin/hobby_form.html", profile=get_profile(), hobby=hobby)
        db.execute(
            """UPDATE hobbies SET title = ?, slug = ?, subtitle = ?, description = ?,
            body = ?, cover_image = ?, sort_order = ?, is_published = ? WHERE id = ?""",
            (
                title,
                unique_slug(title, hobby_id),
                request.form.get("subtitle", "").strip(),
                request.form.get("description", "").strip(),
                request.form.get("body", "").strip(),
                cover,
                int(request.form.get("sort_order", "0") or 0),
                1 if request.form.get("is_published") == "on" else 0,
                hobby_id,
            ),
        )
        db.commit()
        flash("Страница обновлена.", "success")
        return redirect(url_for("admin_hobby_edit", hobby_id=hobby_id))
    return render_template(
        "admin/hobby_form.html",
        profile=get_profile(),
        hobby=hobby,
        gallery=get_hobby_gallery(hobby_id),
    )


@app.post("/admin/hobbies/<int:hobby_id>/delete")
@admin_required
def admin_hobby_delete(hobby_id):
    db = get_db()
    hobby = db.execute("SELECT * FROM hobbies WHERE id = ?", (hobby_id,)).fetchone()
    if hobby is None:
        abort(404)
    filenames = [hobby["cover_image"]]
    filenames.extend(
        row["filename"] for row in db.execute(
            "SELECT filename FROM gallery WHERE hobby_id = ?", (hobby_id,)
        ).fetchall()
    )
    db.execute("DELETE FROM hobbies WHERE id = ?", (hobby_id,))
    db.commit()
    for filename in filenames:
        remove_image(filename)
    flash("Страница удалена.", "success")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/hobbies/<int:hobby_id>/gallery")
@admin_required
def admin_gallery_upload(hobby_id):
    db = get_db()
    hobby = db.execute("SELECT id FROM hobbies WHERE id = ?", (hobby_id,)).fetchone()
    if hobby is None:
        abort(404)
    files = [item for item in request.files.getlist("images") if item and item.filename]
    if not files:
        flash("Выбери хотя бы одно изображение.", "error")
        return redirect(url_for("admin_hobby_edit", hobby_id=hobby_id))
    if len(files) > 8:
        flash("За один раз можно загрузить не более 8 фотографий.", "error")
        return redirect(url_for("admin_hobby_edit", hobby_id=hobby_id))
    saved = []
    try:
        for file in files:
            saved.append(save_image(file))
    except ValueError as error:
        for filename in saved:
            remove_image(filename)
        flash(str(error), "error")
        return redirect(url_for("admin_hobby_edit", hobby_id=hobby_id))
    for filename in saved:
        db.execute(
            "INSERT INTO gallery (hobby_id, filename, caption) VALUES (?, ?, '')",
            (hobby_id, filename),
        )
    db.commit()
    flash(f"Загружено фотографий: {len(saved)}.", "success")
    return redirect(url_for("admin_hobby_edit", hobby_id=hobby_id))


@app.post("/admin/gallery/<int:image_id>/delete")
@admin_required
def admin_gallery_delete(image_id):
    db = get_db()
    image = db.execute("SELECT * FROM gallery WHERE id = ?", (image_id,)).fetchone()
    if image is None:
        abort(404)
    db.execute("DELETE FROM gallery WHERE id = ?", (image_id,))
    db.commit()
    remove_image(image["filename"])
    flash("Фотография удалена.", "success")
    return redirect(url_for("admin_hobby_edit", hobby_id=image["hobby_id"]))


@app.errorhandler(404)
def not_found(_error):
    return render_template("errors/404.html", profile=get_profile()), 404


@app.errorhandler(400)
def bad_request(error):
    return render_template("errors/400.html", profile=get_profile(), error=error), 400


if __name__ == "__main__":
    if not SECRET_KEY or not ADMIN_PASSWORD:
        raise RuntimeError(
            "Не найдены настройки безопасности. Сначала запустите setup.bat "
            "или выполните: python setup.py"
        )
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=False)
