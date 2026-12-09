"""Точка входа анализа: ИИ, если настроен ключ, иначе встроенные правила."""
from .. import api_client
from .ai import analyze_with_ai
from .requirements import extract_requirements
from .result import build_analysis_result
from .quality import analyze_quality_with_rules
from .rules import analyze_requirement


def _analyze_with_rules(resume, vacancy, fallback_reason=None, quality=None):
    """Сопоставить требования локально; проверка качества выполняется независимо."""
    resume_text = str(resume or "").strip()
    quality = quality or analyze_quality_with_rules(resume_text, fallback_reason=fallback_reason)
    extracted = extract_requirements(vacancy)
    if not extracted:
        return {
            "error": "Не удалось извлечь требования из текста вакансии. Добавьте раздел «Требования» или отдельные пункты соискательских навыков и попробуйте снова.",
            "quality": quality,
        }

    rows = [analyze_requirement(resume_text, req) for req in extracted]
    result = build_analysis_result(rows, "rules", quality=quality)
    if fallback_reason:
        result["notice"] = (
            "ИИ-анализ временно недоступен; соответствие требованиям проверено встроенными правилами. "
            "Сверяйте результат вручную: резервный режим менее гибок, чем языковая модель."
        )
    return result


def analyze(resume, vacancy):
    resume_text = str(resume or "").strip()
    vacancy_text = str(vacancy or "").strip()
    if api_client.is_configured():
        try:
            ai_result = analyze_with_ai(resume_text, vacancy_text)
            if not ai_result.get("error"):
                return ai_result
            # При невозможности сопоставить требования по ответу модели пробуем правила,
            # но сохраняем полноценную ИИ-оценку качества, если она уже получена.
            return _analyze_with_rules(
                resume_text,
                vacancy_text,
                fallback_reason=ai_result["error"],
                quality=ai_result.get("quality"),
            )
        except api_client.APIClientError as exc:
            return _analyze_with_rules(resume_text, vacancy_text, fallback_reason=str(exc))

    return _analyze_with_rules(resume_text, vacancy_text)
