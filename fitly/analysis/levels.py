"""Уровень владения навыком: что требует вакансия и что действительно подтверждает резюме.

Общие правила для анализа по правилам и для проверки ответа ИИ:
- упоминание технологии (например, в перечне навыков) — ещё не опыт;
- описание задачи с технологией («Писал аналитические запросы в PostgreSQL») —
  подтверждённое практическое применение, но не «уверенный» уровень;
- уровень засчитывается, только если он прямо указан в резюме (словами или сроком опыта);
- если вакансия уровень не требует, его отсутствие в резюме недостатком не считается.
"""
import re

from .vocabulary import ACTION_WORDS

LEVEL_ORDER = {"basic": 1, "confident": 2, "advanced": 3}
LEVEL_LABELS = {"basic": "базовый", "confident": "уверенный", "advanced": "продвинутый"}

_REQUIRED_LEVEL_PATTERNS = (
    ("advanced", r"продвинут\w*|глубок\w*|экспертн\w*|эксперт\w*|отличн\w* знан\w*|"
                 r"advanced|expert|deep knowledge|in-depth"),
    ("confident", r"уверенн\w*|хорош\w* знан\w*|хорош\w* владен\w*|свободн\w* владен\w*|"
                  r"strong|solid|proficien\w*|confident"),
    ("basic", r"базов\w*|начальн\w*|основ\w* |basic|familiarity|понимани\w* основ"),
)

# Уровень, прямо названный кандидатом рядом с навыком.
_STATED_LEVEL_PATTERNS = (
    ("advanced", r"продвинут\w*|эксперт\w*|глубок\w* знан\w*|advanced|expert"),
    ("confident", r"уверенн\w*|свободн\w* владе\w*|хорош\w* знан\w*|хорош\w* владе\w*|"
                  r"strong|proficien\w*|confident"),
    ("basic", r"базов\w*|начальн\w*|basic|beginner"),
)
_YEARS_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*\+?\s*(?:год|года|лет|years?|yrs?)\b", re.I
)
_LIST_CONTEXT = re.compile(
    r"^\s*(?:навыки|ключевые навыки|стек|технологии|инструменты|skills|tech stack|stack)\s*[:—-]", re.I
)
LEVEL_WORDS = re.compile(
    r"\b(?:уверенн\w*|продвинут\w*|базов\w*|начальн\w*|глубок\w*|экспертн\w*|"
    r"strong|solid|advanced|basic|expert)\s*", re.I
)


def required_level(requirement):
    """Уровень, который вакансия явно требует в формулировке пункта, или None."""
    text = str(requirement or "").lower().replace("ё", "е")
    for level, pattern in _REQUIRED_LEVEL_PATTERNS:
        if re.search(pattern, text, re.I):
            return level
    return None


def stated_level(fragment):
    """Уровень, прямо указанный в цитате резюме. Срок опыта 3+ лет считаем «уверенным»."""
    text = str(fragment or "").lower().replace("ё", "е")
    for level, pattern in _STATED_LEVEL_PATTERNS:
        if re.search(pattern, text, re.I):
            return level
    years = [float(value.replace(",", ".")) for value in _YEARS_RE.findall(text)]
    if years:
        best = max(years)
        if best >= 3:
            return "confident"
        if best >= 1:
            return "basic"
    return None


def is_skill_list(fragment):
    """Строка вида «Навыки: Python, SQL» — перечень, а не описание опыта."""
    return bool(_LIST_CONTEXT.search(str(fragment or "")))


def evidence_kind(fragment):
    """practice — описано применение; mention — навык только назван; none — цитаты нет."""
    text = str(fragment or "").strip()
    if not text:
        return "none"
    if _LIST_CONTEXT.search(text):
        return "mention"
    if ACTION_WORDS.search(text):
        return "practice"
    return "mention"


def assess(requirement, evidence, status):
    """Уточняет статус с учётом уровня и возвращает (status, reason, evidence_kind).

    status — предварительный статус (covered/partial/missing) по найденной цитате.
    Уровень никогда не повышает статус выше подтверждённого цитатой.
    """
    kind = evidence_kind(evidence)
    if status == "missing" or kind == "none":
        return "missing", "В резюме нет фрагмента, который подтверждает это требование.", "none"

    level = required_level(requirement)
    have = stated_level(evidence)

    if kind == "mention":
        if level:
            return "partial", (
                "Навык только упомянут, без описания задач. Вакансия требует уровень «%s», "
                "из резюме он не следует." % LEVEL_LABELS[level]
            ), kind
        return "partial", (
            "Навык упомянут, но без описания задачи или результата. "
            "Добавьте фразу, что именно вы делали с ним в проекте, — только если такой опыт был."
        ), kind

    # Описано практическое применение.
    if status == "partial":
        return "partial", "Найден близкий опыт, но он покрывает требование не полностью.", kind
    if not level or level == "basic":
        return "covered", "Опыт применения подтверждён описанием задачи в резюме.", kind
    if have and LEVEL_ORDER[have] >= LEVEL_ORDER[level]:
        return "covered", (
            "Опыт применения подтверждён, уровень «%s» прямо указан в резюме." % LEVEL_LABELS[level]
        ), kind
    return "partial", (
        "Практический опыт подтверждён, но вакансия требует уровень «%s», а в резюме он прямо не указан "
        "и из одной задачи не следует. Если опыт глубже, опишите объём и сложность задач." % LEVEL_LABELS[level]
    ), kind
