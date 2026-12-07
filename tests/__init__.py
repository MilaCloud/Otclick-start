"""Изоляция тестов от локальных настроек разработчика.

Тесты не должны зависеть от .env и переменных окружения на машине: например,
FITLY_COOKIE_SECURE=1 запрещает отправку cookie по HTTP, и тестовый сервер
не видит сессию, а настоящий ROUTMY_API_KEY отправляет анализ во внешний ИИ.
Каждый тестовый модуль импортирует этот пакет до импорта fitly.
"""
import importlib
import os
import sys

os.environ["FITLY_SKIP_DOTENV"] = "1"
for _name in list(os.environ):
    if _name.startswith("ROUTMY_") or (_name.startswith("FITLY_") and _name != "FITLY_SKIP_DOTENV"):
        del os.environ[_name]

# `python -m unittest` без -s tests сначала обходит пакет fitly и успевает прочитать
# настройки до очистки. Пересчитываем их уже из чистого окружения.
if "fitly.config" in sys.modules:
    importlib.reload(sys.modules["fitly.config"])
