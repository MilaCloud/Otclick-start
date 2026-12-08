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


class RateLimiter:
    """Счётчик запросов в скользящем окне: register, analyze, interview, letter.

    hit() учитывает запрос и возвращает, сколько секунд ждать (0 — можно).
    Отклонённый запрос в окно не засчитывается.
    """

    def __init__(self, limits):
        # limits: {"имя": (max_requests, window_seconds)}
        self.limits = dict(limits)
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, name, key) -> int:
        if name not in self.limits:
            return 0
        max_requests, window = self.limits[name]
        now = time.monotonic()
        with self._lock:
            hits = self._hits[(name, key)]
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= max_requests:
                return int(window - (now - hits[0])) + 1
            hits.append(now)
            # Не даём словарю расти бесконечно: чистим пустые ключи при большом размере.
            if len(self._hits) > 10_000:
                for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > window]:
                    self._hits.pop(stale, None)
        return 0
