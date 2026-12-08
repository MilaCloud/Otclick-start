"""Регистрация, вход, выход, текущий пользователь и смена пароля."""
from ... import config
from ...auth import AuthError
from ..request import HttpError


def _read(handler):
    return handler.read_json_object(config.MAX_AUTH_BODY, "Некорректный размер запроса.")


def _auth_error(exc):
    extra = {"retry_after": exc.retry_after} if exc.retry_after else {}
    return HttpError(exc.status, exc.message, **extra)


def register(handler):
    data = _read(handler)
    handler.check_rate_limit("register", "ip:" + handler.client_ip)
    try:
        user, token, claimed = handler.context.auth.register(
            data.get("email"), data.get("password"), data.get("name", ""),
            user_agent=handler.headers.get("User-Agent", ""),
        )
    except AuthError as exc:
        raise _auth_error(exc) from exc
    if claimed:
        handler.context.interview_sessions.claim_orphan_sessions(user["id"])
    handler.set_session_cookie(token)
    handler.send_json({"user": user, "claimed_existing_data": claimed}, 201)


def login(handler):
    data = _read(handler)
    try:
        user, token = handler.context.auth.login(
            data.get("email"), data.get("password"),
            ip=handler.client_ip,
            user_agent=handler.headers.get("User-Agent", ""),
        )
    except AuthError as exc:
        raise _auth_error(exc) from exc
    handler.set_session_cookie(token)
    handler.send_json({"user": user})


def logout(handler):
    handler.context.auth.logout(handler.session_token)
    handler.clear_session_cookie()
    handler.send_json({"ok": True})


def me(handler):
    handler.send_json({"user": handler.current_user})


def change_password(handler):
    data = _read(handler)
    try:
        handler.context.auth.change_password(
            handler.current_user["id"], data.get("current_password"), data.get("new_password"),
            handler.session_token,
        )
    except AuthError as exc:
        raise _auth_error(exc) from exc
    handler.send_json({"ok": True, "notice": "Пароль изменён. Остальные устройства вышли из аккаунта."})


def delete_account(handler):
    """Удаляет аккаунт и все данные пользователя. Нужен текущий пароль."""
    data = _read(handler)
    user_id = handler.current_user["id"]
    try:
        handler.context.auth.delete_account(user_id, data.get("password"))
    except AuthError as exc:
        raise _auth_error(exc) from exc
    handler.context.interview_sessions.forget_user(user_id)
    handler.clear_session_cookie()
    handler.send_json({"ok": True, "notice": "Аккаунт и все данные удалены."})
