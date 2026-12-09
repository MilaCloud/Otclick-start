"""Проверка качества текста резюме: ИИ-оценка и локальный резервный режим.

Стилистические признаки не позволяют достоверно определить авторство текста.
Поэтому проверка возможных следов ИИ формулируется как оценка шаблонности,
а не как доказательство использования нейросети.
"""
import re
from collections import Counter


CHECKS = {
    "water": {
        "title": "Вода и общие фразы",
        "description": "Клише, самооценки и утверждения без конкретных действий или результата.",
        "recommendation": "Замените общие качества конкретными задачами, личными действиями и результатами.",
    },
    "repetition": {
        "title": "Однотипные формулировки",
        "description": "Повторы слов, одинаковое начало пунктов и дублирующие друг друга предложения.",
        "recommendation": "Объедините повторы и разнообразьте описание опыта: задача, действие, результат.",
    },
    "complexity": {
        "title": "Заумные и перегруженные фразы",
        "description": "Канцелярит, чрезмерно сложные обороты и длинные предложения без ясного смысла.",
        "recommendation": "Упростите фразы, оставив точные профессиональные термины там, где они действительно нужны.",
    },
    "ai_patterns": {
        "title": "Возможные шаблонные следы ИИ",
        "description": "Слишком универсальные, гладкие или шаблонные обороты без индивидуальных деталей.",
        "recommendation": "Проверьте такие формулировки вручную и замените их фактами из собственного опыта.",
    },
}

_LEVELS = {"low": "Низкий", "medium": "Умеренный", "high": "Высокий"}
_LEVEL_ALIASES = {
    "low": "low", "низкий": "low", "нет": "low", "минимальный": "low", "не выявлено": "low",
    "medium": "medium", "средний": "medium", "умеренный": "medium", "moderate": "medium",
    "high": "high", "высокий": "high", "значительный": "high", "сильный": "high",
}

# Слова и конструкции, которые сами по себе не являются ошибкой, но часто
# превращают описание опыта в декларации без проверяемого содержания.
_WATER_PATTERNS = (
    r"ответственн\w+", r"коммуникабельн\w+", r"стрессоустойчив\w+",
    r"быстро обучаюсь", r"быстро учусь", r"нацелен\w* на результат",
    r"ориентирован\w* на результат", r"активная жизненная позиция",
    r"легко нахожу общий язык", r"профессионал своего дела",
    r"обладаю широким спектром", r"высокая мотивация",
    r"готов\w* к любым задачам", r"эффективно решаю поставленные задачи",
    r"имею отличные коммуникативные навыки", r"умею работать в команде",
)

_COMPLEX_PATTERNS = (
    r"осуществлял\w* деятельность по", r"производил\w* работы по",
    r"в рамках реализации", r"в части обеспечения", r"осуществление мероприятий",
    r"посредством осуществления", r"в целях повышения", r"имело место быть",
    r"данный вышеуказанный", r"вышеперечисленный",
)

_AI_PATTERNS = (
    r"обладаю обширным опытом", r"стремлюсь к постоянному развитию",
    r"вношу значимый вклад", r"комплексный подход к решению задач",
    r"высокомотивированный специалист", r"высоко мотивированный специалист",
    r"эффективно справляюсь с поставленными задачами",
    r"ориентирован\w* на достижение высоких результатов",
    r"готов\w* внести свой вклад в развитие компании",
    r"обладаю уникальным сочетанием навыков",
)


def _sentences(text):
    """Вернуть непустые фрагменты, сохраняя исходные формулировки для примеров."""
    chunks = re.split(r"(?<=[.!?])\s+|\n+", str(text or ""))
    return [chunk.strip(" \t\r\u2022-*–—") for chunk in chunks if chunk.strip(" \t\r\u2022-*–—")]


def _matches(text, patterns, limit=4):
    found = []
    seen = set()
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            value = match.group(0).strip()
            key = re.sub(r"\s+", " ", value.lower())
            if key and key not in seen:
                seen.add(key)
                found.append(value)
                if len(found) >= limit:
                    return found
    return found


def _check(key, level, comment, evidence=None, recommendation=None):
    definition = CHECKS[key]
    return {
        "key": key,
        "title": definition["title"],
        "level": level,
        "level_label": _LEVELS[level],
        "comment": str(comment or "")[:900],
        "evidence": list(evidence or [])[:4],
        "recommendation": str(recommendation or definition["recommendation"])[:500],
    }


def _score_for_checks(checks):
    # Категории имеют одинаковый вес; высокий риск снижает оценку сильнее среднего.
    penalty = {"low": 0, "medium": 12, "high": 25}
    return max(0, min(100, 100 - sum(penalty.get(item["level"], 0) for item in checks)))


def _status_for_score(score):
    if score >= 85:
        return "good", "Хорошее качество"
    if score >= 65:
        return "attention", "Есть что улучшить"
    return "poor", "Требуется доработка"


def _assemble_quality(checks, summary, score, mode, notice):
    score = max(0, min(100, int(score)))
    status, status_label = _status_for_score(score)
    return {
        "title": "Качество резюме",
        "score": score,
        "status": status,
        "status_label": status_label,
        "summary": str(summary or "")[:1200],
        "checks": checks,
        "analysis_mode": mode,
        "notice": notice,
    }


def analyze_quality_with_rules(resume, fallback_reason=None):
    """Проверка качества без внешнего ИИ: осторожные текстовые эвристики."""
    text = str(resume or "")
    sentences = _sentences(text)
    normalised_sentences = [re.sub(r"[^\w]+", " ", item.lower().replace("ё", "е")).strip() for item in sentences]

    water = _matches(text, _WATER_PATTERNS)
    if len(water) >= 4:
        water_level = "high"
        water_comment = "Найдено несколько общих самооценок и клише, которые не показывают конкретный вклад."
    elif len(water) >= 2:
        water_level = "medium"
        water_comment = "Есть общие формулировки; часть из них лучше заменить проверяемыми примерами."
    elif water:
        water_level = "low"
        water_comment = "Найдено отдельное общее утверждение. Оно не критично, но будет полезнее с конкретным примером."
    else:
        water_level = "low"
        water_comment = "Явных распространённых клише не найдено. Проверьте, чтобы обязанности были дополнены личными действиями и результатами."
    water_check = _check("water", water_level, water_comment, water)

    duplicate_sentences = []
    sentence_counts = Counter(normalised_sentences)
    for sentence, normalised in zip(sentences, normalised_sentences):
        if normalised and sentence_counts[normalised] > 1 and len(sentence.split()) >= 4:
            if sentence not in duplicate_sentences:
                duplicate_sentences.append(sentence)
    starts = Counter()
    start_examples = {}
    for sentence in sentences:
        words = re.findall(r"[a-zа-яё]{3,}", sentence.lower().replace("ё", "е"))
        if len(words) >= 5:
            prefix = " ".join(words[:2])
            starts[prefix] += 1
            start_examples.setdefault(prefix, sentence)
    repeated_prefixes = [key for key, count in starts.items() if count >= 3]
    repetition_evidence = duplicate_sentences[:3]
    for prefix in repeated_prefixes:
        example = start_examples[prefix]
        if example not in repetition_evidence:
            repetition_evidence.append(example)
    repeated_prefix_count = max([starts[key] for key in repeated_prefixes] or [0])
    if duplicate_sentences or repeated_prefix_count >= 4:
        repetition_level = "high"
        repetition_comment = "Обнаружены повторяющиеся предложения или одинаковое начало нескольких пунктов."
    elif repeated_prefix_count == 3:
        repetition_level = "medium"
        repetition_comment = "Несколько пунктов начинаются одинаково; текст можно сделать разнообразнее и конкретнее."
    else:
        repetition_level = "low"
        repetition_comment = "Явных дублей и повторяющихся конструкций по простым текстовым правилам не найдено."
    repetition_check = _check("repetition", repetition_level, repetition_comment, repetition_evidence)

    complex_phrases = _matches(text, _COMPLEX_PATTERNS)
    long_sentences = [item for item in sentences if len(item.split()) > 35]
    complex_evidence = list(complex_phrases)
    complex_evidence.extend(item[:260] for item in long_sentences[:2] if item not in complex_evidence)
    if len(complex_phrases) >= 3 or len(long_sentences) >= 2:
        complexity_level = "high"
        complexity_comment = "Есть перегруженные канцелярские обороты или несколько очень длинных предложений."
    elif complex_phrases or long_sentences:
        complexity_level = "medium"
        complexity_comment = "Найдены отдельные тяжёлые обороты или длинные предложения; попробуйте упростить их."
    else:
        complexity_level = "low"
        complexity_comment = "Явных признаков канцелярита по локальным правилам не найдено. Профессиональные термины сами по себе не считаются недостатком."
    complexity_check = _check("complexity", complexity_level, complexity_comment, complex_evidence)

    ai_markers = _matches(text, _AI_PATTERNS)
    if len(ai_markers) >= 3:
        ai_level = "high"
        ai_comment = "Есть несколько универсальных шаблонных оборотов. Это повод перечитать текст, но не доказательство его генерации ИИ."
    elif ai_markers:
        ai_level = "medium"
        ai_comment = "Найден отдельный оборот, похожий на типовой шаблон. По одной фразе нельзя определить авторство текста."
    else:
        ai_level = "low"
        ai_comment = "Очевидные шаблонные обороты из локального списка не найдены. Локальная проверка не умеет надёжно определять авторство текста."
    ai_check = _check("ai_patterns", ai_level, ai_comment, ai_markers)

    checks = [water_check, repetition_check, complexity_check, ai_check]
    score = _score_for_checks(checks)
    issues = [item["title"].lower() for item in checks if item["level"] != "low"]
    summary = (
        "Стоит обратить внимание на: %s." % ", ".join(issues)
        if issues else
        "Локальная проверка не нашла выраженных проблем по выбранным признакам. Это не заменяет редакторскую оценку."
    )
    notice = (
        "Выполнена резервная проверка по текстовым эвристикам: ИИ-оценка недоступна (%s). "
        "Определить использование нейросети только по стилю достоверно нельзя." % fallback_reason
        if fallback_reason else
        "Проверка выполнена по локальным текстовым эвристикам. Для более тонкой оценки стиля и шаблонности подключите ИИ. "
        "Признаки ИИ не являются доказательством авторства."
    )
    return _assemble_quality(checks, summary, score, "rules", notice)


def normalize_ai_quality(raw_quality, resume):
    """Проверить структуру и все приведённые моделью цитаты из резюме."""
    if not isinstance(raw_quality, dict):
        return None
    raw_checks = raw_quality.get("checks")
    if not isinstance(raw_checks, list):
        return None
    indexed = {}
    for item in raw_checks:
        if isinstance(item, dict):
            key = str(item.get("key") or "").strip()
            if key in CHECKS:
                indexed[key] = item
    if set(indexed) != set(CHECKS):
        return None

    checks = []
    for key in CHECKS:
        item = indexed[key]
        raw_level = str(item.get("level") or "").strip().lower()
        level = _LEVEL_ALIASES.get(raw_level)
        if not level:
            return None
        raw_evidence = item.get("evidence_quotes", item.get("evidence", []))
        if isinstance(raw_evidence, str):
            raw_evidence = [raw_evidence]
        if not isinstance(raw_evidence, list):
            raw_evidence = []
        # Модель не может показать читателю цитату, которой нет в исходном резюме.
        evidence = []
        for quote in raw_evidence:
            quote = str(quote or "").strip()
            if quote and len(quote) <= 500 and _quote_is_present(resume, quote) and quote not in evidence:
                evidence.append(quote)
            if len(evidence) >= 4:
                break
        comment = str(item.get("comment") or item.get("details") or "").strip()
        recommendation = str(item.get("recommendation") or "").strip()
        if not comment:
            return None
        checks.append(_check(key, level, comment, evidence, recommendation or None))

    raw_score = raw_quality.get("score")
    try:
        score = int(round(float(raw_score)))
    except (TypeError, ValueError):
        score = _score_for_checks(checks)
    summary = str(raw_quality.get("summary") or "").strip()
    if not summary:
        return None
    return _assemble_quality(
        checks,
        summary,
        score,
        "ai",
        "Проверка качества выполнена языковой моделью. Стилистические признаки не доказывают, что текст написан нейросетью.",
    )


def _quote_is_present(source, quote):
    """Точное совпадение цитаты с допуском к разному количеству пробелов."""
    quote_normalised = re.sub(r"\s+", " ", str(quote or "").lower().replace("ё", "е")).strip()
    source_normalised = re.sub(r"\s+", " ", str(source or "").lower().replace("ё", "е")).strip()
    return bool(quote_normalised) and quote_normalised in source_normalised
