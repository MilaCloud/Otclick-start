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
    if _name.startswith("ROUTMY_") or (_name.startswith("FITLY_") and _name not in {"FITLY_SKIP_DOTENV", "FITLY_DISABLE_RATE_LIMITS"}):
        del os.environ[_name]

# Лимиты частоты запросов отключены: тесты много раз регистрируются с 127.0.0.1.
# Сами лимиты проверяются в test_hardening.py на отдельном RateLimiter.
os.environ["FITLY_DISABLE_RATE_LIMITS"] = "1"

# `python -m unittest` без -s tests сначала обходит пакет fitly и успевает прочитать
# настройки до очистки. Пересчитываем их уже из чистого окружения.
if "fitly.config" in sys.modules:
    importlib.reload(sys.modules["fitly.config"])
