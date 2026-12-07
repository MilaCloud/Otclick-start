"""Нормализация текста и словоформ."""
import re


def norm(text):
    return re.sub(r"\s+", " ", str(text).lower().replace("ё", "е")).strip()


def has_term(text, patterns):
    value = norm(text)
    return any(re.search(pattern, value, re.I) for pattern in patterns)


def stem(word):
    """Небольшая нормализация окончаний для поиска русских/английских словоформ."""
    word = word.lower().replace("ё", "е")
    suffixes = sorted((
        "иями", "ями", "ами", "ого", "ему", "ому", "ыми", "ими", "ее", "ие", "ые", "ое",
        "ей", "ий", "ый", "ой", "ая", "яя", "ую", "юю", "ам", "ям", "ах", "ях", "ом", "ем",
        "ов", "ев", "ью", "ия", "ья", "иям", "ать", "ять", "ить", "ться", "тся", "ed", "ing", "es", "s"
    ), key=len, reverse=True)
    for suffix in suffixes:
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word
