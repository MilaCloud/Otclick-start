"""Авторизация: пользователи, пароли, сессии и защита от перебора.

Публичный интерфейс:
    from fitly.auth import AuthService, AuthError
"""
from .service import AuthError, AuthService
from .throttle import RateLimiter

__all__ = ["AuthError", "AuthService", "RateLimiter"]
