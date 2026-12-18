from pathlib import Path
import secrets

base = Path(__file__).resolve().parent
env_file = base / ".env"

if env_file.exists():
    print("Файл .env уже существует. Настройки не изменены.")
else:
    admin_password = secrets.token_urlsafe(14)
    secret_key = secrets.token_urlsafe(48)
    env_file.write_text(
        f"SECRET_KEY={secret_key}\nADMIN_PASSWORD={admin_password}\n",
        encoding="utf-8",
    )
    print("Настройки безопасности созданы. Сохрани пароль администратора:")
    print()
    print(f"Пароль админки: {admin_password}")
    print()
    print("Он также сохранён в файле .env. Не публикуй этот файл.")
