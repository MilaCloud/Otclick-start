"""Служебные эндпоинты: статус ИИ, проверка живости и история."""
from ... import api_client, database
from ..request import HttpError


def get_status(handler):
    configured = api_client.is_configured()
    handler.send_json({
        "api_configured": configured,
        "provider": "rout.my Responses API",
        "model": api_client.model_name() if configured else None,
    })


def healthz(handler):
    """Проверка для Docker и балансировщика: сервер отвечает и база открывается."""
    try:
        database.ping(handler.context.database_file)
    except Exception as exc:
        raise HttpError(503, "База данных недоступна.") from exc
    handler.send_json({"status": "ok"})


def get_history(handler):
    try:
        handler.send_json(database.list_history(
            database_file=handler.context.database_file, user_id=handler.user_id
        ))
    except Exception as exc:
        raise HttpError(500, "Не удалось загрузить историю.") from exc


def get_dashboard(handler):
    try:
        handler.send_json(database.dashboard_summary(
            database_file=handler.context.database_file, user_id=handler.user_id
        ))
    except Exception as exc:
        raise HttpError(500, "Не удалось загрузить данные кабинета.") from exc
