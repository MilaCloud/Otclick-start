"""Извлечение требований из текста вакансии."""
import re

from .text import norm
from .vocabulary import (
    BULLET_PREFIX, DESIRABLE_MARKERS, MANDATORY_MARKERS, REQUIREMENT_HEADER, SKILLS,
)


def _contains_known_skill(value):
    """True only when a fragment contains a named skill from the local dictionary."""
    candidate = norm(value)
    return any(re.search(alias, candidate, re.I) for aliases in SKILLS.values() for alias in aliases)


def split_requirement_line(value):
    """Разделяет перечисления, но не отрывает смысловые дополнения союзами «и/and»."""
    value = BULLET_PREFIX.sub("", value).strip().strip(";,. ")
    if not value:
        return []

    chunks = re.split(r"\s*(?:;|\||•|●)\s*|\s*,\s*|(?<=[.!?])\s+", value)
    expanded = []
    for chunk in chunks:
        chunk = chunk.strip(" .;,:–—-")
        if not chunk:
            continue
        conjunction_parts = [part.strip(" .;,:–—-") for part in re.split(r"\s+(?:и|and)\s+", chunk, flags=re.I)]
        # «Python и Django» — два самостоятельных навыка; «работа в команде и самостоятельно» —
        # одно составное качество, поэтому по одному союзу строку не разрезаем.
        if len(conjunction_parts) > 1 and all(part and _contains_known_skill(part) for part in conjunction_parts):
            expanded.extend(conjunction_parts)
        else:
            expanded.append(chunk)

    if len(expanded) > 1 and any(len(part) < 2 for part in expanded):
        return [value]
    return expanded or [value]


def clean_candidate(value):
    value = BULLET_PREFIX.sub("", value).strip(" \t\r\n•●▪◦*-–—;,:.")
    value = re.sub(r"\s+", " ", value)
    return value


def extract_requirements(vacancy):
    """Извлекает отдельные пункты из разделов требований и явных формулировок вакансии."""
    lines = vacancy.replace("\r", "").split("\n")
    candidates = []
    in_requirements = False
    current_weight = 1.0

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        line_for_header = BULLET_PREFIX.sub("", line)

        # Заголовок раздела может содержать пункты сразу после двоеточия.
        header_match = REQUIREMENT_HEADER.search(line_for_header)
        if header_match:
            in_requirements = True
            header_and_tail = header_match.group("tail").strip(" :—-\t")
            header_and_tail = re.split(
                r"\s+(?:обязанности|задачи|условия|мы предлагаем|о компании|о нас|responsibilities|what we offer)\s*[:—–-]",
                header_and_tail, maxsplit=1, flags=re.I
            )[0].strip()
            current_weight = 0.75 if DESIRABLE_MARKERS.search(line) else (1.5 if MANDATORY_MARKERS.search(line) else 1.0)
            if header_and_tail:
                for part in split_requirement_line(header_and_tail):
                    candidates.append((part, current_weight))
            continue

        # Следующий похожий на заголовок раздел завершает блок требований.
        if in_requirements and re.match(
            r"^(?:обязанности|задачи|мы предлагаем|условия|о компании|о нас|"
            r"responsibilities|what we offer|about us)\b", norm(line), re.I
        ):
            in_requirements = False
            continue

        if in_requirements:
            if DESIRABLE_MARKERS.search(line):
                current_weight = 0.75
            elif MANDATORY_MARKERS.search(line):
                current_weight = 1.5
            for part in split_requirement_line(line):
                candidates.append((part, current_weight))

    # Если структурированного раздела нет, используем маркированные пункты,
    # но не превращаем список обязанностей в список требований.
    if not candidates:
        in_duties = False
        for raw_line in lines:
            line = raw_line.strip()
            clean_line = BULLET_PREFIX.sub("", line)
            if re.search(
                r"(?:^|[.!?]\s+)(?:обязанности|задачи|что предстоит делать|responsibilities|your responsibilities)\b",
                norm(clean_line), re.I
            ):
                in_duties = True
                continue
            if re.match(r"^(?:условия|мы предлагаем|о компании|о нас|what we offer|about us)\b", norm(clean_line), re.I):
                in_duties = False
                continue
            if not in_duties and BULLET_PREFIX.match(line):
                for part in split_requirement_line(line):
                    candidates.append((part, 1.0))

    # Резервный путь: извлекаем предложения с явной формулировкой требования.
    if not candidates:
        text = re.sub(r"\s+", " ", vacancy)
        sentences = re.split(r"(?<=[.!?])\s+|\s*[;\n]\s*", text)
        for sentence in sentences:
            if re.search(
                r"опыт работы|требуется|необходимо|обязательно|знание|владение|умение|"
                r"навыки|уверенное пользование|кандидат должен|должен знать|должен уметь|"
                r"нужно знать|будет плюсом|experience with|knowledge of|must have|required|"
                r"you must|you should know|you have experience|must be able to|nice to have", sentence, re.I
            ):
                for part in split_requirement_line(sentence):
                    candidates.append((part, 1.5 if MANDATORY_MARKERS.search(sentence) else 1.0))


    result, positions = [], {}
    for candidate, weight in candidates:
        item = clean_candidate(candidate)
        item_norm = norm(item)
        if len(item_norm) < 2 or len(item_norm) > 220:
            continue
        if re.fullmatch(r"(?:требования|навыки|обязанности|квалификация|requirements|skills)", item_norm):
            continue
        if len(item_norm.split()) > 24:
            # Длинное описание разбивается на отдельные предложения, если возможно.
            subparts = re.split(r"(?<=[.!?])\s+", item)
            if len(subparts) > 1:
                for subpart in subparts:
                    sub = clean_candidate(subpart)
                    key = norm(sub)
                    if len(key) >= 2 and key not in positions:
                        positions[key] = len(result)
                        result.append({"text": sub, "weight": weight})
            continue
        if item_norm in positions:
            index = positions[item_norm]
            result[index]["weight"] = max(result[index]["weight"], weight)
        else:
            positions[item_norm] = len(result)
            result.append({"text": item, "weight": weight})

    return result


def requirement_patterns(requirement, implied=False):
    """Возвращает только алиасы, которые буквально встречаются в требовании.

    Нельзя переносить остальные алиасы совпавшей группы: для PostgreSQL это
    иначе добавило бы общий шаблон SQL и давало ложные совпадения с MySQL/NoSQL.

    implied=True добавляет алиасы группы, только если в требовании назван сам
    навык группы (её первый алиас): «SQL» подтверждается запросами в PostgreSQL,
    а «PostgreSQL» по-прежнему не подтверждается общим «SQL».
    """
    candidate = norm(requirement)
    matches = []
    for aliases in SKILLS.values():
        group_named = bool(re.search(aliases[0], candidate, re.I))
        for alias in aliases:
            if re.search(alias, candidate, re.I) or (implied and group_named):
                matches.append(alias)
    return list(dict.fromkeys(matches))
