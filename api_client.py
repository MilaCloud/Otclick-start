# -*- coding: utf-8 -*-
#!/usr/bin/env python3
"""Единый клиент rout.my Responses API для серверных модулей Otclick.

Ключ API читается только на сервере из окружения или локального .env-файла.
В браузер ключ никогда не передаётся. Используется только стандартная библиотека Python.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.abspath(__file__))


class APIClientError(RuntimeError):
    """Ошибка конфигурации или вызова языковой модели."""


def _load_dotenv() -> None:
    """Загружает простые KEY=VALUE записи из .env, не перезаписывая окружение."""
    path = os.path.join(ROOT, ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as file:
            for raw_line in file:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        # Невозможность прочитать .env не должна раскрывать путь или останавливать импорт.
        return


_load_dotenv()


def is_configured() -> bool:
    """True, если ключ задан в переменных окружения или .env."""
    return bool(os.environ.get("ROUTMY_API_KEY", "").strip())


def model_name() -> str:
    return os.environ.get("ROUTMY_MODEL", "qwen/qwen3.7-max").strip() or "qwen/qwen3.7-max"


def _extract_output_text(response: Dict[str, Any]) -> str:
    direct = response.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    chunks = []
    for item in response.get("output", []) or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content", []) or []:
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text")
                if isinstance(text, str) and text:
                    chunks.append(text)
    return "\n".join(chunks).strip()


def complete_json(
    instructions: str,
    payload: Dict[str, Any],
    *,
    max_output_tokens: int = 3000,
    timeout: int | None = None,
) -> Dict[str, Any]:
    """Вызывает Responses API и возвращает распарсенный JSON-объект."""
    api_key = os.environ.get("ROUTMY_API_KEY", "").strip()
    if not api_key:
        raise APIClientError("Не задан ROUTMY_API_KEY. Добавьте API-ключ rout.my в файл .env.")

    base_url = os.environ.get("ROUTMY_BASE_URL", "https://api.rout.my/v1").strip().rstrip("/")
    if not base_url:
        base_url = "https://api.rout.my/v1"
    if base_url.endswith("/responses"):
        endpoint = base_url
    else:
        endpoint = base_url + "/responses"

    try:
        timeout_seconds = int(timeout or os.environ.get("ROUTMY_TIMEOUT", "75"))
    except (TypeError, ValueError):
        timeout_seconds = 75
    timeout_seconds = max(10, min(timeout_seconds, 180))

    body = {
        "model": model_name(),
        "instructions": instructions,
        "input": json.dumps(payload, ensure_ascii=False),
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": max(256, min(int(max_output_tokens), 12000)),
        "store": False,
    }
    request = Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout_seconds) as result:
            raw = result.read().decode("utf-8")
    except HTTPError as exc:
        details = ""
        try:
            error_body = json.loads(exc.read().decode("utf-8"))
            details = str(error_body.get("error", {}).get("message", ""))
        except Exception:
            details = ""
        if exc.code in (401, 403):
            raise APIClientError("API отклонил ключ или у ключа нет доступа. Проверьте ROUTMY_API_KEY.") from exc
        if exc.code == 429:
            raise APIClientError("Превышен лимит запросов или средств API. Проверьте лимиты аккаунта.") from exc
        safe_details = details[:350] if details else ""
        raise APIClientError("Ошибка языковой модели (HTTP %s). %s" % (exc.code, safe_details)) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise APIClientError("Не удалось связаться с API. Проверьте интернет, ROUTMY_BASE_URL и повторите запрос.") from exc

    try:
        response = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise APIClientError("API вернул некорректный JSON-ответ.") from exc

    output_text = _extract_output_text(response)
    if not output_text:
        status = response.get("status", "неизвестен")
        raise APIClientError("Модель не вернула текстовый результат (статус: %s)." % status)

    # JSON mode обеспечивает синтаксис JSON, но содержимое дополнительно проверяется.
    try:
        parsed = json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise APIClientError("Модель вернула результат, который не удалось разобрать как JSON.") from exc
    if not isinstance(parsed, dict):
        raise APIClientError("Модель вернула JSON не в виде объекта.")
    return parsed
