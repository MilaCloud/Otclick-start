"""Загрузка .env из корня проекта. Вызывается первой строкой config.py,
поэтому все переменные (FITLY_*, ROUTMY_*) видны настройкам и ИИ-клиенту.
Переменные, уже заданные в окружении, не перезаписываются.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_dotenv() -> None:
    path = os.path.join(ROOT, ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "rb") as file:
            raw_data = file.read()
        try:
            dotenv_text = raw_data.decode("utf-8-sig")
        except UnicodeDecodeError:
            # На Windows .env иногда сохраняют в ANSI/Windows-1251. Логирование ещё
            # не настроено, поэтому предупреждение уходит прямо в stderr.
            sys.stderr.write("WARNING: файл .env не в UTF-8, читаем как Windows-1251. "
                             "Пересохраните его в UTF-8, чтобы ключи не исказились.\n")
            try:
                dotenv_text = raw_data.decode("cp1251")
            except UnicodeDecodeError:
                dotenv_text = raw_data.decode("cp1252", errors="replace")
        for raw_line in dotenv_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        return


# FITLY_SKIP_DOTENV=1 отключает чтение .env (так делают тесты, чтобы локальные
# настройки разработчика не влияли на результат).
if os.environ.get("FITLY_SKIP_DOTENV") != "1":
    load_dotenv()
