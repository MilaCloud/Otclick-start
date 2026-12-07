"""Точка входа анализа: ИИ, если настроен ключ, иначе встроенные правила."""
from .. import api_client
from .ai import analyze_with_ai
from .requirements import extract_requirements
from .result import build_analysis_result
from .rules import analyze_requirement


def analyze(resume, vacancy):
    if api_client.is_configured():
        try:
            return analyze_with_ai(resume.strip(), vacancy.strip())
        except api_client.APIClientError as exc:
            return {"error": "Анализ через ИИ API не выполнен: %s" % str(exc)}

    extracted = extract_requirements(vacancy)
    if not extracted:
        return {
            "error": "Не удалось извлечь требования из текста вакансии. Добавьте раздел «Требования» или отдельные пункты соискательских навыков и попробуйте снова."
        }
    resume_text = resume.strip()
    rows = [analyze_requirement(resume_text, req) for req in extracted]
    return build_analysis_result(rows, "rules")
