"""Анализ резюме через языковую модель с проверкой цитат."""
import re

from .. import api_client
from .requirements import clean_candidate
from .result import build_analysis_result
from .text import norm
from .vocabulary import DESIRABLE_MARKERS, MANDATORY_MARKERS


def _normalised_quote(value):
    return re.sub(r"\s+", " ", str(value or "").lower().replace("ё", "е")).strip()


def _quote_is_present(source, quote):
    quote_norm = _normalised_quote(quote)
    return bool(quote_norm) and quote_norm in _normalised_quote(source)


def _find_source_quote(source, quote):
    """Найти точную цитату с допуском к разному количеству пробелов."""
    words = str(quote or "").strip().split()
    if not words:
        return None
    pattern = r"\s+".join(re.escape(word) for word in words)
    return re.search(pattern, str(source or ""), re.I)


def _validated_importance(vacancy, source_quote, model_importance):
    """Проверяет важность по маркерам в контексте самой вакансии."""
    fallback = str(model_importance or "normal").lower()
    if fallback not in {"required", "normal", "preferred"}:
        fallback = "normal"
    quote_match = _find_source_quote(vacancy, source_quote)
    if not quote_match:
        return fallback

    start, end = quote_match.span()
    line_start = vacancy.rfind("\n", 0, start) + 1
    line_end = vacancy.find("\n", end)
    if line_end < 0:
        line_end = len(vacancy)
    same_line = vacancy[line_start:line_end]

    # Контекст действует до следующего раздела (например, «Обязанности» или «Условия»).
    prefix = vacancy[:start]
    context_start = max(0, start - 1200)
    context = prefix[context_start:]
    reset_pattern = re.compile(
        r"(?im)^\s*(?:обязанности|задачи|условия|мы предлагаем|о компании|о нас|"
        r"responsibilities|what we offer|about us)\b[^\n]*"
    )
    resets = list(reset_pattern.finditer(context))
    if resets:
        context = context[resets[-1].end():]

    desirable_before = list(DESIRABLE_MARKERS.finditer(context))
    mandatory_before = list(MANDATORY_MARKERS.finditer(context))
    desirable_same_line = bool(DESIRABLE_MARKERS.search(same_line))
    mandatory_same_line = bool(MANDATORY_MARKERS.search(same_line))

    if desirable_same_line or desirable_before:
        return "preferred"
    if mandatory_same_line or mandatory_before:
        return "required"
    return fallback


def analyze_with_ai(resume, vacancy):
    instructions = """Ты — эксперт по анализу резюме. Сопоставь резюме и вакансию строго по текстам.
Верни только JSON-объект с ключом requirements — массивом объектов.
Каждый объект: text (короткое понятное название требования), source_quote (дословная непрерывная цитата из вакансии, подтверждающая, что это именно требование к кандидату), importance (required, preferred или normal), status (covered, partial или missing), evidence_quote (дословная непрерывная цитата из резюме либо пустая строка), reason (краткое объяснение на русском).
Извлекай только требования к кандидату: навыки, опыт, знания, образование, языки, инструменты и компетенции. Не превращай обязанности работодателя, описание компании, условия или преимущества вакансии в требования. Не добавляй знаний и технологий, которых нет в вакансии. Не объединяй несвязанные требования. Разбивай составные требования на отдельные проверяемые пункты: например, «6+ лет общего опыта, из них 2+ года в роли lead» — это два отдельных требования («6+ лет общего опыта» и «2+ года опыта в роли lead»), каждое со своей дословной source_quote из вакансии. Не теряй уточнения, ограничения, числа, уровни и специализации. Сохраняй важные условия, например уровень опыта или владение конкретной технологией.
Для evidence_quote используй только точный непрерывный фрагмент резюме — не пересказывай своими словами. Если подтверждения нет, status=missing и evidence_quote пустая строка. Если есть лишь косвенное или неполное подтверждение, status=partial. Если есть прямое и достаточное подтверждение, status=covered. Не выдумывай цитаты. source_quote также должен быть дословным фрагментом вакансии.
importance=required для явно обязательных условий, preferred для желательных/будет плюсом, normal для остальных. Если требования извлечь нельзя, верни пустой массив."""
    response = api_client.complete_json(
        instructions,
        {"resume": resume, "vacancy": vacancy},
        max_output_tokens=5000,
    )
    raw_rows = response.get("requirements")
    if not isinstance(raw_rows, list):
        raise api_client.APIClientError("Модель не вернула список требований. Повторите анализ.")

    weights = {"required": 1.5, "normal": 1.0, "preferred": 0.75}
    rows = []
    seen = set()
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        text = clean_candidate(str(item.get("text") or item.get("source_quote") or ""))
        source_quote = str(item.get("source_quote") or "").strip()
        key = norm(text)
        # Оставляем только требования, для которых модель указала реальную цитату вакансии.
        if not key or key in seen or not source_quote or not _quote_is_present(vacancy, source_quote):
            continue
        if len(text) > 220:
            continue
        seen.add(key)

        evidence = str(item.get("evidence_quote") or "").strip()
        evidence_valid = bool(evidence and _quote_is_present(resume, evidence))
        status = str(item.get("status") or "partial").lower()
        if not evidence_valid or status == "missing":
            evidence = ""
            status = "missing"
        elif status not in ("covered", "partial"):
            status = "partial"
        importance = _validated_importance(vacancy, source_quote, item.get("importance"))
        reason = str(item.get("reason") or "").strip()
        rows.append({
            "requirement": text,
            "status": status,
            "evidence": evidence,
            "weight": weights[importance],
            "coverage": 1.0 if status == "covered" else (0.5 if status == "partial" else 0.0),
            "reason": reason[:600],
            "source_quote": source_quote[:600],
        })

    if not rows:
        return {"error": "ИИ не смог извлечь подтверждённые текстом требования из вакансии. Проверьте текст вакансии и повторите анализ."}
    return build_analysis_result(rows, "ai", api_client.model_name())
