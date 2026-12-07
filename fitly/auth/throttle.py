"""Ограничение попыток входа: защита от перебора паролей."""
import threading
import time
from collections import defaultdict, deque


class LoginThrottle:
    """Не больше max_failures неудачных попыток за window_seconds на ключ.

    Ключи — IP-адрес и email по отдельности: перебор одного аккаунта с
    разных адресов и перебор разных аккаунтов с одного адреса оба упираются в лимит.
    Хранится в памяти процесса: после перезапуска счётчики обнуляются.
    """

    def __init__(self, max_failures: int = 5, window_seconds: int = 15 * 60):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key, now):
        attempts = self._failures[key]
        while attempts and now - attempts[0] > self.window_seconds:
            attempts.popleft()
        if not attempts:
            self._failures.pop(key, None)
        return attempts

    def retry_after(self, *keys) -> int:
        """Сколько секунд ждать до следующей попытки (0, если можно)."""
        now = time.monotonic()
        wait = 0
        with self._lock:
            for key in keys:
                attempts = self._prune(key, now)
                if len(attempts) >= self.max_failures:
                    wait = max(wait, int(self.window_seconds - (now - attempts[0])) + 1)
        return wait

    def record_failure(self, *keys) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                self._failures[key].append(now)

    def reset(self, *keys) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)
