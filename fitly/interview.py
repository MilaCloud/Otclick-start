#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Логика тренировки собеседования Fitly.

Модуль не зависит от веб-фреймворка: его можно импортировать из app.py,
использовать отдельно и покрывать тестами. В одной сессии задаётся ровно
четыре разных вопроса. После ответа на четвёртый вопрос сессия завершается.

При наличии ROUTMY_API_KEY вопросы и оценки ответов формируются языковой моделью rout.my.
Если API недоступен или не настроен, модуль использует локальную резервную логику.
Это учебная обратная связь, а не автоматическое решение о найме.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional

from . import api_client

QUESTIONS_PER_SESSION = 4
SESSION_TTL_SECONDS = 60 * 60
MAX_SESSIONS = 256
MAX_SESSIONS_PER_USER = 5

_WORD_RE = re.compile(r"[a-zа-яё][a-zа-яё0-9+#.]*", re.I)
_ACTION_RE = re.compile(
    r"\b(разработ\w*|создал\w*|настро\w*|внедрил\w*|реализ\w*|"
    r"автоматизир\w*|анализир\w*|исправил\w*|оптимизир\w*|"
    r"проверил\w*|тестировал\w*|руководил\w*|организовал\w*|"
    r"отвечал\w*|подготовил\w*|сделал\w*|провел\w*|использовал\w*|"
    r"built|created|implemented|developed|tested|managed|improved|"
    r"designed|analysed|analyzed|maintained|fixed|led|used)\b",
    re.I,
)
_RESULT_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|процент\w*|раза|раз|мс|секунд\w*|минут\w*|"
    r"час\w*|дней|дня|гб|мб|запис\w*|пользовател\w*)?"
    r"|результат\w*|сократил\w*|увеличил\w*|снизил\w*|ускорил\w*|"
    r"улучшил\w*|достиг\w*|вырос\w*|уменьшил\w*",
    re.I,
)
_STOP_WORDS = {
    "и", "в", "во", "на", "по", "для", "с", "со", "от", "до", "из", "за",
    "при", "над", "под", "без", "о", "об", "у", "к", "как", "что", "это",
    "а", "но", "или", "либо", "the", "a", "an", "and", "or", "of", "to",
    "for", "with", "in", "on", "at", "by", "from", "as", "is", "are", "be",
    "have", "has", "опыт", "работы", "работа", "знание", "навык", "навыки",
    "умение", "владение", "понимание", "требование", "требования", "кандидат",
    "обязательно", "желательно", "уверенный", "базовый", "базовое", "хороший",
}

# Тип вопроса намеренно меняется от вопроса к вопросу, а не повторяется по кругу.
_QUESTION_TEMPLATES = (
    "Приведите конкретный пример, когда вы применяли требование «{requirement}». "
    "Какую задачу решали и за что отвечали лично вы?",
    "Представьте, что на проекте нужно выполнить задачу, связанную с «{requirement}». "
    "С чего вы начнёте и какие шаги предпримете?",
    "Какая сложность или ошибка может возникнуть при работе с «{requirement}»? "
    "Как вы будете искать причину и проверять исправление?",
    "Как вы подтвердите свой уровень в теме «{requirement}»? "
    "Расскажите о результате, критериях успеха и о том, что сделали лично вы.",
)


def _normalise(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").lower().replace("ё", "е")).strip()


def _stem(word: str) -> str:
    """Упрощённая нормализация окончаний для русских и английских слов."""
    suffixes = (
        "иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими", "ее", "ие", "ые",
        "ое", "ей", "ий", "ый", "ой", "ая", "яя", "ую", "юю", "ам", "ям", "ах",
        "ях", "ом", "ем", "ов", "ев", "ью", "ия", "ья", "ать", "ять", "ить",
        "ться", "тся", "ing", "ed", "es", "s",
    )
    for suffix in sorted(suffixes, key=len, reverse=True):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word


def _tokens(value: str) -> List[str]:
    found: List[str] = []
    for match in _WORD_RE.finditer(_normalise(value)):
        token = _stem(match.group(0))
        if len(token) > 2 and token not in _STOP_WORDS and token not in found:
            found.append(token)
    return found


def _clean_requirements(requirements: Iterable[Any]) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    seen = set()
    priority = {"missing": 0, "partial": 1, "covered": 2}

    for item in requirements:
        if isinstance(item, dict):
            text = str(item.get("requirement") or item.get("text") or "").strip()
            status = str(item.get("status") or "").strip().lower()
            weight = item.get("weight", 1.0)
        else:
            text, status, weight = str(item).strip(), "", 1.0
        key = _normalise(text)
        if len(key) < 2 or key in seen:
            continue
        seen.add(key)
        try:
            numeric_weight = float(weight)
        except (TypeError, ValueError):
            numeric_weight = 1.0
        cleaned.append({
            "text": text,
            "status": status,
            "weight": numeric_weight if numeric_weight > 0 else 1.0,
            "priority": priority.get(status, 3),
        })

    # Вопросы в первую очередь затрагивают пробелы из последнего анализа.
    cleaned.sort(key=lambda row: (row["priority"], -row["weight"]))
    return cleaned


def _make_questions(requirements: List[Dict[str, Any]], session_number: int) -> List[Dict[str, str]]:
    """Создаёт четыре различных вопроса, даже если требований меньше четырёх."""
    if not requirements:
        raise ValueError("Для тренировки нужны требования, извлечённые из вакансии.")

    questions: List[Dict[str, str]] = []
    used = set()
    req_count = len(requirements)
    for index in range(QUESTIONS_PER_SESSION):
        # Ротация приоритетного требования между сессиями меняет порядок фокусов.
        requirement_index = (index + session_number) % req_count
        requirement = requirements[requirement_index]["text"]
        template_index = index  # Все четыре смысловых типа встречаются ровно по одному разу.
        question = _QUESTION_TEMPLATES[template_index].format(requirement=requirement)
        if question in used:
            # Практически недостижимо, но гарантируем уникальность и для необычных строк.
            question += " Приведите другой пример, не повторяя предыдущий ответ."
        used.add(question)
        questions.append({
            "text": question,
            "requirement": requirement,
            "kind": ("experience", "approach", "problem_solving", "results")[index],
        })
    return questions



def _make_questions_with_ai(requirements: List[Dict[str, Any]], session_number: int):
    """Запрашивает у модели 4 неповторяющихся вопроса; возвращает fallback при сбое."""
    kinds = ("experience", "approach", "problem_solving", "results")
    instructions = """Ты — опытный HR-интервьюер. Создай ровно четыре разных вопроса для тренировочного собеседования на основе переданных требований вакансии.
Верни только JSON-объект с ключом questions — массивом из 4 объектов: requirement_index (целый индекс требования из входного массива), question (один естественный вопрос на русском языке), kind (одно из experience, approach, problem_solving, results).
Вопросы должны проверять разные аспекты: реальный опыт и личный вклад; рабочий подход; решение сложной ситуации; результат и критерии успеха. Не повторяй формулировки или смысл. Используй только переданные требования, ничего не выдумывай о кандидате. Формулируй вопросы открыто, без подсказки правильного ответа. Сессия номер {session_number} — меняй формулировки между сессиями.""".format(session_number=session_number)
    payload = {
        "requirements": [
            {"text": item["text"], "status": item.get("status", ""), "weight": item.get("weight", 1)}
            for item in requirements
        ],
        "session_number": session_number,
    }
    try:
        response = api_client.complete_json(instructions, payload, max_output_tokens=1800)
        raw_questions = response.get("questions")
        if not isinstance(raw_questions, list) or len(raw_questions) != QUESTIONS_PER_SESSION:
            raise api_client.APIClientError("Модель не вернула четыре вопроса.")
        result = []
        seen = set()
        for item in raw_questions:
            if not isinstance(item, dict):
                raise api_client.APIClientError("Некорректный формат вопроса.")
            try:
                requirement_index = int(item.get("requirement_index"))
            except (TypeError, ValueError):
                raise api_client.APIClientError("Модель вернула неизвестное требование.")
            if requirement_index < 0 or requirement_index >= len(requirements):
                raise api_client.APIClientError("Вопрос ссылается на неизвестное требование.")
            question_text = re.sub(r"\s+", " ", str(item.get("question") or "")).strip()
            key = _normalise(question_text)
            if len(question_text) < 25 or key in seen:
                raise api_client.APIClientError("Модель вернула пустой или повторяющийся вопрос.")
            seen.add(key)
            kind = str(item.get("kind") or "experience").strip().lower()
            if kind not in kinds:
                kind = kinds[len(result)]
            result.append({
                "text": question_text[:700],
                "requirement": requirements[requirement_index]["text"],
                "kind": kind,
            })
        return result, True, ""
    except Exception as exc:
        warning = str(exc) if isinstance(exc, api_client.APIClientError) else "Непредвиденная ошибка API генерации вопросов."
        return _make_questions(requirements, session_number), False, warning


def _evaluate_answer_with_ai(answer: str, question: Dict[str, str]):
    """Оценивает содержательный ответ моделью; при API-сбое возвращает None."""
    instructions = """Ты — объективный тренер собеседований. Оцени только качество данного ответа на конкретный вопрос и его связь с требованием вакансии. Не делай выводов о личности кандидата и не требуй опыта, которого нет в вопросе.
Верни только JSON-объект со следующими полями: score (целое 0..100), level (короткая оценка на русском), feedback (2-4 предложения с конкретной обратной связью), strengths (массив до 4 сильных сторон), improvements (массив до 4 конкретных улучшений), metrics (объект relevance, detail, actions, result — целые 0..100).
Шкала: relevance — насколько ответ отвечает на вопрос и связан с требованием; detail — конкретика и структура; actions — что человек делал лично; result — результат, метрика или проверяемый критерий. Не завышай балл за общие фразы. Если ответ не отвечает на вопрос, оцени низко. Не выдумывай детали, достижения или метрики. Обратная связь должна учитывать именно текст ответа."""
    payload = {
        "question": question.get("text", ""),
        "requirement": question.get("requirement", ""),
        "answer": answer,
    }
    try:
        response = api_client.complete_json(instructions, payload, max_output_tokens=1400)
        score = max(0, min(100, int(response.get("score", 0))))
        metrics_raw = response.get("metrics") if isinstance(response.get("metrics"), dict) else {}
        metrics = {}
        for key in ("relevance", "detail", "actions", "result"):
            try:
                metrics[key] = max(0, min(100, int(metrics_raw.get(key, 0))))
            except (TypeError, ValueError):
                metrics[key] = 0
        strengths = response.get("strengths") if isinstance(response.get("strengths"), list) else []
        improvements = response.get("improvements") if isinstance(response.get("improvements"), list) else []
        strengths = [str(item).strip()[:300] for item in strengths if str(item).strip()][:4]
        improvements = [str(item).strip()[:300] for item in improvements if str(item).strip()][:4]
        feedback = str(response.get("feedback") or "Ответ оценён языковой моделью.").strip()[:1200]
        level = str(response.get("level") or ("Сильный ответ" if score >= 80 else "Хороший ответ" if score >= 60 else "Нужно усилить" if score >= 40 else "Недостаточно конкретики")).strip()[:100]
        if not feedback:
            raise api_client.APIClientError("Модель не вернула обратную связь по ответу.")
        return {
            "score": score,
            "level": level,
            "feedback": feedback,
            "strengths": strengths,
            "improvements": improvements,
            "metrics": metrics,
            "skipped": False,
            "evaluation_mode": "ai",
        }, ""
    except Exception as exc:
        warning = str(exc) if isinstance(exc, api_client.APIClientError) else "Непредвиденная ошибка API оценки ответа."
        return None, warning


def evaluate_answer(answer: str, requirement: str, skipped: bool = False) -> Dict[str, Any]:
    """Оценивает ответ по понятным эвристическим критериям и возвращает обратную связь."""
    clean_answer = str(answer or "").strip()
    if skipped or not clean_answer:
        return {
            "score": 0,
            "level": "Пропущен",
            "feedback": "Вопрос пропущен. На итоговый балл этот ответ влияет как 0.",
            "strengths": [],
            "improvements": [
                "Подготовьте хотя бы один реальный пример, связанный с требованием «%s»." % requirement
            ],
            "metrics": {"relevance": 0, "detail": 0, "actions": 0, "result": 0},
            "skipped": True,
        }

    words = _tokens(clean_answer)
    requirement_tokens = _tokens(requirement)
    matched = [token for token in requirement_tokens if token in words]
    relevance = 100 if not requirement_tokens else round(100 * len(matched) / len(requirement_tokens))

    word_count = len(_WORD_RE.findall(clean_answer))
    detail = min(100, round(word_count / 45 * 100))
    has_actions = bool(_ACTION_RE.search(clean_answer))
    actions = 100 if has_actions else 25
    has_result = bool(_RESULT_RE.search(clean_answer))
    result = 100 if has_result else 20

    score = round(relevance * 0.35 + detail * 0.20 + actions * 0.25 + result * 0.20)
    improvements: List[str] = []
    strengths: List[str] = []

    if relevance >= 60:
        strengths.append("Ответ связан с темой вопроса.")
    else:
        improvements.append("Явно свяжите пример с требованием «%s»." % requirement)
    if detail >= 65:
        strengths.append("Есть достаточно подробностей.")
    else:
        improvements.append("Добавьте контекст: задача, ограничения и масштаб работы.")
    if has_actions:
        strengths.append("Описаны конкретные действия.")
    else:
        improvements.append("Уточните, что именно вы сделали лично, а не только команда.")
    if has_result:
        strengths.append("Указан результат или способ измерить эффект.")
    else:
        improvements.append("Добавьте итог: цифру, метрику, изменение или критерий успешности.")

    if score >= 80:
        level = "Сильный ответ"
    elif score >= 60:
        level = "Хороший ответ"
    elif score >= 40:
        level = "Нужно усилить"
    else:
        level = "Недостаточно конкретики"

    feedback = " ".join(strengths[:2]) if strengths else "Попробуйте сделать ответ более конкретным."
    if improvements:
        feedback += " Следующий шаг: " + " ".join(improvements[:2])

    return {
        "score": score,
        "level": level,
        "feedback": feedback,
        "strengths": strengths,
        "improvements": improvements,
        "metrics": {
            "relevance": relevance,
            "detail": detail,
            "actions": actions,
            "result": result,
        },
        "skipped": False,
    }


class InterviewSessionManager:
    """Потокобезопасное хранилище короткоживущих сессий тренировки."""

    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS, max_sessions: int = MAX_SESSIONS,
                 storage: Any = None, max_sessions_per_user: int = MAX_SESSIONS_PER_USER):
        self.ttl_seconds = ttl_seconds
        self.max_sessions = max_sessions
        self.max_sessions_per_user = max_sessions_per_user
        self.storage = storage
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._session_counter = 0
        if self.storage is not None:
            cutoff = time.time() - self.ttl_seconds
            for session_id, payload in self.storage.load_interview_sessions(cutoff):
                self._sessions[session_id] = payload
            self._cleanup()

    def claim_orphan_sessions(self, user_id: str) -> None:
        """Отдаёт первому пользователю сессии, созданные до появления авторизации."""
        with self._lock:
            for session in self._sessions.values():
                if session.get("user_id") is None:
                    session["user_id"] = user_id

    def forget_user(self, user_id: str) -> None:
        """Убирает из памяти все тренировки пользователя (при удалении аккаунта)."""
        with self._lock:
            for session_id in [sid for sid, s in self._sessions.items() if s.get("user_id") == user_id]:
                self._sessions.pop(session_id, None)

    def _trim_user_sessions(self, user_id: Optional[str]) -> None:
        """Один пользователь держит не больше max_sessions_per_user тренировок:
        лишние вытесняются только у него, чужие сессии не трогаются."""
        if user_id is None:
            return
        own = sorted(
            (sid for sid, s in self._sessions.items() if s.get("user_id") == user_id),
            key=lambda sid: self._sessions[sid]["created_at"],
        )
        while len(own) >= self.max_sessions_per_user:
            self._sessions.pop(own.pop(0), None)

    def _persist_session(self, session_id: str, session: Dict[str, Any]) -> None:
        if self.storage is not None:
            self.storage.save_interview_session(session_id, session)

    def _cleanup(self, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        expired = [
            session_id for session_id, session in self._sessions.items()
            if now - session["created_at"] > self.ttl_seconds
        ]
        for session_id in expired:
            self._sessions.pop(session_id, None)
        while len(self._sessions) >= self.max_sessions:
            oldest_id = min(self._sessions, key=lambda sid: self._sessions[sid]["created_at"])
            self._sessions.pop(oldest_id, None)

    def start_session(self, requirements: Iterable[Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        cleaned = _clean_requirements(requirements)
        if not cleaned:
            raise ValueError("Не найдены требования вакансии. Сначала выполните анализ резюме и вакансии.")

        with self._lock:
            self._cleanup()
            self._session_counter += 1
            session_number = self._session_counter - 1

        if api_client.is_configured():
            questions, ai_questions, api_warning = _make_questions_with_ai(cleaned, session_number)
        else:
            questions, ai_questions, api_warning = _make_questions(cleaned, session_number), False, ""

        with self._lock:
            self._trim_user_sessions(user_id)
            self._cleanup()
            session_id = uuid.uuid4().hex
            self._sessions[session_id] = {
                "created_at": time.time(),
                "requirements": cleaned,
                "questions": questions,
                "answers": [],
                "current_index": 0,
                "finished": False,
                "ai_questions": ai_questions,
                "ai_evaluations": 0,
                "api_warnings": [api_warning] if api_warning else [],
                "user_id": user_id,
            }
            self._persist_session(session_id, self._sessions[session_id])
            return {
                "session_id": session_id,
                "question": questions[0]["text"],
                "question_number": 1,
                "total_questions": QUESTIONS_PER_SESSION,
                "requirement": questions[0]["requirement"],
                "ai_enabled": api_client.is_configured(),
                "question_source": "ai" if ai_questions else "rules",
                "notice": "Вопросы сформированы ИИ." if ai_questions else ("Используются резервные вопросы по шаблонам." if api_client.is_configured() else "Используются вопросы по шаблонам."),
            }

    def submit_answer(self, session_id: str, answer: str = "", skip: bool = False,
                      user_id: Optional[str] = None) -> Dict[str, Any]:
        if not session_id:
            raise ValueError("Не указан идентификатор сессии. Начните тренировку заново.")

        with self._lock:
            self._cleanup()
            session = self._sessions.get(session_id)
            # Чужая сессия выглядит так же, как несуществующая: id не раскрывается.
            if session is None or (user_id is not None and session.get("user_id") != user_id):
                raise ValueError("Сессия не найдена или истекла. Начните тренировку заново.")
            if session["finished"]:
                raise ValueError("Эта тренировка уже завершена. Начните новую сессию.")

            index = session["current_index"]
            question = session["questions"][index]
            if skip:
                evaluation = evaluate_answer(answer, question["requirement"], skipped=True)
                evaluation["evaluation_mode"] = "rules"
            elif api_client.is_configured():
                evaluation, api_warning = _evaluate_answer_with_ai(str(answer or "").strip(), question)
                if evaluation is None:
                    evaluation = evaluate_answer(answer, question["requirement"], skipped=False)
                    evaluation["evaluation_mode"] = "rules_fallback"
                    if api_warning:
                        session["api_warnings"].append(api_warning)
                else:
                    session["ai_evaluations"] += 1
            else:
                evaluation = evaluate_answer(answer, question["requirement"], skipped=False)
                evaluation["evaluation_mode"] = "rules"
            session["answers"].append({
                "question_number": index + 1,
                "question": question["text"],
                "requirement": question["requirement"],
                "answer": "" if skip else str(answer or "").strip(),
                **evaluation,
            })
            session["current_index"] += 1

            if session["current_index"] == QUESTIONS_PER_SESSION:
                session["finished"] = True
                result = self._build_result(session["answers"])
                answered_count = sum(not item["skipped"] for item in session["answers"])
                if session["ai_questions"] and answered_count > 0 and session["ai_evaluations"] == answered_count:
                    result["evaluation_mode"] = "ai"
                elif session["ai_questions"] or session["ai_evaluations"]:
                    result["evaluation_mode"] = "mixed"
                else:
                    result["evaluation_mode"] = "rules"
                if result["evaluation_mode"] == "ai":
                    result["notice"] = "Вопросы и оценка ответов сформированы языковой моделью. Балл служит учебной обратной связью, а не решением о найме."
                elif result["evaluation_mode"] == "mixed":
                    result["notice"] = "Часть вопросов или оценок сформирована ИИ. Балл служит учебной обратной связью, а не решением о найме."
                if session["api_warnings"]:
                    result["api_warning"] = "Некоторые запросы к ИИ не выполнились; для них использована резервная оценка."
                session["result"] = result
                self._persist_session(session_id, session)
                return {
                    "finished": True,
                    "question_number": QUESTIONS_PER_SESSION,
                    "total_questions": QUESTIONS_PER_SESSION,
                    "answer_feedback": evaluation,
                    "result": result,
                }

            self._persist_session(session_id, session)
            next_index = session["current_index"]
            next_question = session["questions"][next_index]
            return {
                "finished": False,
                "question_number": next_index + 1,
                "total_questions": QUESTIONS_PER_SESSION,
                "answer_feedback": evaluation,
                "next_question": next_question["text"],
                "next_requirement": next_question["requirement"],
            }

    def get_session_info(self, session_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Возвращает состояние сессии, чтобы пользователь мог продолжить после обновления страницы."""
        if not session_id:
            raise ValueError("Не указан идентификатор сессии. Начните тренировку заново.")
        with self._lock:
            self._cleanup()
            session = self._sessions.get(session_id)
            # Чужая сессия выглядит так же, как несуществующая: id не раскрывается.
            if session is None or (user_id is not None and session.get("user_id") != user_id):
                raise ValueError("Сессия не найдена или истекла. Начните тренировку заново.")
            if session.get("finished"):
                return {
                    "session_id": session_id,
                    "finished": True,
                    "result": session.get("result"),
                    "question_number": QUESTIONS_PER_SESSION,
                    "total_questions": QUESTIONS_PER_SESSION,
                }
            index = int(session.get("current_index", 0))
            question = session["questions"][index]
            return {
                "session_id": session_id,
                "finished": False,
                "question": question["text"],
                "question_number": index + 1,
                "total_questions": QUESTIONS_PER_SESSION,
                "requirement": question["requirement"],
                "answers_submitted": len(session.get("answers", [])),
            }

    @staticmethod
    def _build_result(answers: List[Dict[str, Any]]) -> Dict[str, Any]:
        total = len(answers)
        score = round(sum(item["score"] for item in answers) / total) if total else 0
        completed = sum(not item["skipped"] for item in answers)
        skipped = total - completed
        if score >= 80:
            rating = "Сильная подготовка"
            recommendation = "Сохраняйте структуру ответа и готовьте дополнительные примеры из реального опыта."
        elif score >= 60:
            rating = "Хорошая база"
            recommendation = "Уточните личный вклад и добавьте измеримые результаты к примерам."
        elif score >= 40:
            rating = "Есть что усилить"
            recommendation = "Потренируйте ответы по схеме: контекст → задача → личные действия → результат."
        else:
            rating = "Нужна дополнительная подготовка"
            recommendation = "Повторите ключевые требования вакансии и подготовьте конкретные примеры по каждому из них."

        all_improvements: List[str] = []
        for item in answers:
            for tip in item["improvements"]:
                if tip not in all_improvements:
                    all_improvements.append(tip)
        strongest = sorted(answers, key=lambda item: item["score"], reverse=True)[:2]

        return {
            "score": score,
            "rating": rating,
            "recommendation": recommendation,
            "summary": {
                "total_questions": total,
                "answered": completed,
                "skipped": skipped,
            },
            "strongest_answers": [
                {"question_number": item["question_number"], "score": item["score"], "requirement": item["requirement"]}
                for item in strongest if not item["skipped"]
            ],
            "focus_areas": all_improvements[:6],
            "answers": [
                {
                    "question_number": item["question_number"],
                    "question": item["question"],
                    "requirement": item["requirement"],
                    "answer": item.get("answer", ""),
                    "score": item["score"],
                    "level": item["level"],
                    "feedback": item["feedback"],
                    "skipped": item["skipped"],
                }
                for item in answers
            ],
            "score_method": (
                "Итог — среднее арифметическое четырёх ответов. Каждый ответ оценивается по связи с требованием, "
                "подробности, описанию личных действий и конкретному результату. Пропуск оценивается в 0 баллов."
            ),
            "notice": "Оценка сформирована автоматическими текстовыми эвристиками и не заменяет оценку интервьюера.",
        }


if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    demo_logger = logging.getLogger("fitly.interview.demo")
    demo_requirements = ["Python", "SQL и PostgreSQL", "Docker", "Командная разработка"]
    demo_manager = InterviewSessionManager()
    session = demo_manager.start_session(demo_requirements)
    demo_logger.info("Демонстрационная сессия создана.")
    demo_logger.info("Вопрос 1 из 4: %s", session["question"])
    demo_logger.info("Подключите InterviewSessionManager к вашему серверу для интерактивной тренировки.")
