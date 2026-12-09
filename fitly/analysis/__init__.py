"""Анализ соответствия резюме вакансии.

Структура пакета:
    vocabulary.py    — словарь навыков и регулярные выражения
    text.py          — нормализация текста и словоформ
    requirements.py  — извлечение требований из вакансии
    rules.py         — поиск подтверждений в резюме без ИИ
    quality.py       — обязательная отдельная оценка качества резюме
    ai.py            — анализ через языковую модель с проверкой цитат
    result.py        — итоговая оценка и рекомендации
    engine.py        — analyze(): выбор между ИИ и правилами
"""
from .ai import analyze_with_ai
from .engine import analyze
from .requirements import extract_requirements, requirement_patterns, split_requirement_line
from .rules import analyze_requirement
from .quality import analyze_quality_with_rules, normalize_ai_quality

__all__ = [
    "analyze", "analyze_with_ai", "analyze_requirement",
    "extract_requirements", "requirement_patterns", "split_requirement_line",
    "analyze_quality_with_rules", "normalize_ai_quality",
]
