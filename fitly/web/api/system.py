"""Служебные эндпоинты: статус ИИ и история."""
from ... import api_client, database
from ..request import HttpError


def get_status(handler):
    configured = api_client.is_configured()
    handler.send_json({
        "api_configured": configured,
        "provider": "rout.my Responses API",
        "model": api_client.model_name() if configured else None,
    })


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
