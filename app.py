#!/usr/bin/env python3
"""Локальный сервер Fitly: извлечение требований и сопоставление с резюме."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import quote, unquote, urlparse
from email.parser import BytesParser
from email.policy import default as email_policy
from io import BytesIO
import json
import os
import re
from interview import InterviewSessionManager
import api_client
import database

ROOT = os.path.dirname(os.path.abspath(__file__))
DATABASE_FILE = os.environ.get("FITLY_DB_PATH", os.path.join(ROOT, "instance", "fitly.sqlite3"))
TRACKER_DATA_FILE = os.path.join(ROOT, "data", "tracker_jobs.json")

# Таблицы создаются при запуске. Старый JSON-трекер переносится в SQLite однократно.
database.initialize(DATABASE_FILE)
database.import_legacy_tracker(TRACKER_DATA_FILE, DATABASE_FILE)
INTERVIEW_SESSIONS = InterviewSessionManager(storage=database.SQLiteStorage(DATABASE_FILE))


def decode_json_request(raw_body):
    """Декодирует JSON-запросы UTF-8 и поддерживает старые Windows-1251 клиенты."""
    try:
        text = raw_body.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw_body.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise ValueError("Текст запроса имеет неподдерживаемую кодировку. Используйте UTF-8.") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Некорректный JSON в запросе.") from exc


def tracker_list_jobs():
    return database.list_jobs(DATABASE_FILE)


def tracker_add_job(title, company, status):
    return database.add_job(title, company, status, DATABASE_FILE)


def tracker_move_job(job_id, status):
    return database.move_job(job_id, status, DATABASE_FILE)


def tracker_update_job(job_id, title, company, status=None):
    return database.update_job(job_id, title, company, status, DATABASE_FILE)


def tracker_fields_from_vacancy(vacancy):
    """Best-effort extraction of a vacancy title and employer for the tracker."""
    lines = [re.sub(r"\s+", " ", line).strip() for line in str(vacancy or "").splitlines()]
    lines = [line for line in lines if line]

    title = ""
    company = ""
    title_pattern = re.compile(
        r"^(?:должность|название вакансии|вакансия|позиция|job title|position|role)\s*[:—–-]\s*(.+)$",
        re.IGNORECASE,
    )
    company_pattern = re.compile(
        r"^(?:компания|работодатель|организация|company|employer|organization)\s*[:—–-]\s*(.+)$",
        re.IGNORECASE,
    )

    for line in lines:
        match = title_pattern.match(line)
        if match and not title:
            title = match.group(1).strip(" \t-—–:|")
        match = company_pattern.match(line)
        if match and not company:
            company = match.group(1).strip(" \t-—–:|")

    # Common compact format: "Data Analyst | Example Ltd.".
    if lines and (not title or not company):
        first_line = lines[0]
        if "|" in first_line:
            parts = [part.strip() for part in first_line.split("|", 1)]
            if not title and parts[0]:
                title = parts[0]
            if not company and len(parts) > 1 and parts[1]:
                company = parts[1]

    # Otherwise use the first short, non-section line as the vacancy title.
    if not title:
        section_pattern = re.compile(
            r"^(?:требования|обязанности|задачи|условия|о компании|описание|requirements|responsibilities|about us)\b",
            re.IGNORECASE,
        )
        for line in lines:
            candidate = re.sub(r"^[•●▪◦*–—-]+\s*", "", line).strip()
            if candidate and len(candidate) <= 160 and not section_pattern.match(candidate):
                title = candidate
                break

    title = (title or "Вакансия после анализа")[:160]
    company = (company or "Компания не указана")[:160]
    return title, company

def backfill_analysis_job_links():
    """Связывает однозначно совпадающие старые анализы и карточки вакансий."""
    jobs = [job for job in tracker_list_jobs() if not job.get("has_analysis")]
    unlinked = database.list_unlinked_analyses(DATABASE_FILE)

    def normalise(value):
        return re.sub(r"\s+", " ", str(value or "").lower().replace("ё", "е")).strip()

    by_title = {}
    by_title_company = {}
    for job in jobs:
        title_key = normalise(job["title"])
        company_key = normalise(job["company"])
        by_title.setdefault(title_key, []).append(job)
        by_title_company.setdefault((title_key, company_key), []).append(job)

    assigned_job_ids = set()
    for analysis in unlinked:
        title, company = tracker_fields_from_vacancy(analysis.get("vacancy_text", ""))
        title_key = normalise(title)
        if company != "Компания не указана":
            matches = by_title_company.get((title_key, normalise(company)), [])
        else:
            matches = by_title.get(title_key, [])
        # Не связываем автоматически одноимённые вакансии разных компаний.
        # Индексы остаются неизменными, чтобы одна удачная связь не делала
        # следующий неоднозначный анализ ошибочно «однозначным».
        if len(matches) == 1 and matches[0]["id"] not in assigned_job_ids:
            job = matches[0]
            if database.link_analysis_to_job(analysis["id"], job["id"], DATABASE_FILE):
                assigned_job_ids.add(job["id"])


# Словарь используется только для распознавания вариантов написания одного навыка.
# Список требований всегда формируется из конкретного текста вакансии.
SKILLS = {
    "Python": [r"\bpython\b", r"питон"],
    "Django": [r"\bdjango\b", r"джанго"],
    "Go": [r"\bgolang\b", r"\bgo\b"],
    "Redis": [r"\bredis\b"],
    "SQL": [r"\bsql\b", r"\bpostgres(?:ql)?\b", r"структурированн\w* язык запросов"],
    "PostgreSQL": [r"\bpostgres(?:ql)?\b", r"постгрес"],
    "MySQL": [r"\bmysql\b"],
    "Java": [r"\bjava\b"],
    "JavaScript": [r"\bjavascript\b", r"\bjs\b"],
    "TypeScript": [r"\btypescript\b", r"\bts\b"],
    "C++": [r"\bc\+\+(?![a-z0-9])", r"си\+\+"],
    "C#": [r"\bc#(?![a-z0-9])", r"c sharp"],
    "HTML/CSS": [r"\bhtml\b", r"\bcss\b"],
    "Git": [r"\bgit\b", r"гит"],
    "Docker": [r"\bdocker\b", r"докер", r"контейнеризац\w*"],
    "Kubernetes": [r"\bkubernetes\b", r"\bk8s\b", r"кубернетес"],
    "Linux": [r"\blinux\b", r"линукс"],
    "Apache Airflow": [r"apache airflow", r"\bairflow\b"],
    "ETL": [r"\betl\b", r"извлечени\w*.{0,30}преобразован\w*.{0,30}загруз\w*"],
    "Excel": [r"\bexcel\b", r"эксель"],
    "Power BI": [r"power\s*bi"],
    "Tableau": [r"\btableau\b"],
    "Анализ данных": [r"анализ\w*.{0,20}данн\w*", r"data analysis"],
    "Машинное обучение": [r"машинн\w*.{0,20}обучен\w*", r"machine learning"],
    "REST API": [r"rest\s*api", r"restful"],
    "Тестирование": [r"тестирован\w*", r"\bqa\b", r"автоматизац\w*.{0,15}тест"],
    "Командная работа": [r"командн\w*.{0,20}\bработ\w*", r"teamwork"],
    "Коммуникация": [r"коммуникац\w*", r"делов\w*.{0,15}общен\w*", r"communication"],
    "Английский язык": [r"английск\w*.{0,15}язык", r"\benglish\b"],
    "Высшее образование": [r"высш\w*.{0,15}образован\w*", r"бакалавр\w*", r"магистр\w*", r"университет"],
    "Управление проектами": [r"управлен\w*.{0,15}проект\w*", r"project management", r"\bscrum\b", r"\bkanban\b"],
}

REQUIREMENT_HEADER = re.compile(
    r"(?:^|[.!?]\s+)(?:требован\w*(?:\s+к\s+кандидат\w*)?|необходим\w* навыки|"
    r"ключев\w* навыки|навыки и компетенц\w*|квалификац\w*|мы ожидаем|"
    r"ожидания от кандидат\w*|наши ожидания|что мы ждем|кого мы ищем|кого ищем|"
    r"от вас ожида\w*|обязательн\w* навыки|желательн\w* навыки|будет плюсом|"
    r"must[- ]have|required skills|requirements?\b|required qualifications|"
    r"qualifications\b|what you bring|what you (?:will|.?ll) need|what we.?re looking for|"
    r"nice to have|good to have|your skills|skills\b)"
    r"\s*(?::|—|–|-)?\s*(?P<tail>.*)$", re.I
)
DESIRABLE_MARKERS = re.compile(r"желательн\w*|будет плюсом|преимуществом|nice to have|good to have", re.I)
MANDATORY_MARKERS = re.compile(r"обязательн\w*|must[- ]have|required|необходимо|требуется", re.I)
BULLET_PREFIX = re.compile(r"^\s*(?:[•●▪◦*–—-]+|\d+[.)])\s*")

STOP_WORDS = set((
    "и в во на по для с со от до из за при над под без о об у к как что это а но или либо "
    "the a an and or of to for with in on at by from as is are be have has must should "
    "опыт работы работа знание знания навык навыки умение уметь владение понимание "
    "требование требования кандидат кандидату кандидатам желательно обязательно "
    "необходимо требуется иметь быть иметься года лет год минимум плюс будет "
    "разработка разработке разработчиком специалист специалиста уверенное уверенный "
    "уровень use using experience knowledge ability strong good required nice "
).split())

WORD_RE = re.compile(r"[a-zа-яё][a-zа-яё0-9+#]*(?:\.[a-zа-яё0-9+#]+)*", re.I)
ACTION_WORDS = re.compile(
    r"использ\w*|разработ\w*|создал\w*|создан\w*|работал\w*|примен\w*|настро\w*|"
    r"внедрил\w*|реализ\w*|поддерж\w*|писал\w*|участв\w*|руковод\w*|"
    r"автоматиз\w*|обеспеч\w*|провел\w*|выполн\w*|анализир\w*|тестир\w*|"
    r"managed|built|used|developed|implemented|maintained|worked|created|wrote|tested", re.I
)


def norm(text):
    return re.sub(r"\s+", " ", str(text).lower().replace("ё", "е")).strip()


def has_term(text, patterns):
    value = norm(text)
    return any(re.search(pattern, value, re.I) for pattern in patterns)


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


def requirement_patterns(requirement):
    """Возвращает только алиасы, которые буквально встречаются в требовании.

    Нельзя переносить остальные алиасы совпавшей группы: для PostgreSQL это
    иначе добавило бы общий шаблон SQL и давало ложные совпадения с MySQL/NoSQL.
    """
    candidate = norm(requirement)
    matches = []
    for aliases in SKILLS.values():
        for alias in aliases:
            if re.search(alias, candidate, re.I):
                matches.append(alias)
    return list(dict.fromkeys(matches))


def _evidence_quality(fragment, requirement):
    """Оценивает полезность цитаты: конкретное действие, контекст проекта и результат."""
    value = norm(fragment)
    score = 0
    has_action = bool(ACTION_WORDS.search(fragment))
    has_numbers = bool(re.search(r"\d+(?:[.,]\d+)?\s*(?:%|процент\w*|rps|ms|мс|лет|года|years?)?", value, re.I))
    has_project_context = bool(re.search(
        r"проект\w*|сервис\w*|систем\w*|приложен\w*|команд\w*|production|продакшен|клиент\w*|"
        r"результат\w*|производительн\w*|нагрузк\w*|api|баз\w* данных", value, re.I
    ))
    if has_action:
        score += 3
    if has_numbers:
        score += 2
    if has_project_context:
        score += 2
    if any(re.search(pattern, fragment, re.I) for pattern in requirement_patterns(requirement)):
        score += 2
    # Предпочитаем законченные предложения разумной длины очень длинным фрагментам.
    word_count = len(value.split())
    if 8 <= word_count <= 45:
        score += 1
    if word_count > 70:
        score -= 2
    return (score, has_action, has_numbers, -abs(word_count - 24))


def analyze_requirement(resume, requirement):
    text = requirement["text"]
    patterns = requirement_patterns(text)
    hits = []

    if patterns:
        for pattern in patterns:
            for match in re.finditer(pattern, resume, re.I):
                hits.append((match.start(), match.end()))

    # Если синоним из словаря не найден, пробуем сопоставить значимые слова
    # самой формулировки. Это позволяет увидеть частичное подтверждение
    # незнакомого сочетания или близкой словоформы.
    if not hits:
        req_tokens = []
        for match in WORD_RE.finditer(norm(text)):
            token = match.group(0)
            if token not in STOP_WORDS and len(token) > 2:
                normalized = stem(token)
                if normalized and normalized not in req_tokens:
                    req_tokens.append(normalized)

        resume_tokens = {}
        for match in WORD_RE.finditer(resume.lower().replace("ё", "е")):
            normalized = stem(match.group(0))
            resume_tokens.setdefault(normalized, []).append((match.start(), match.end()))

        matched_tokens = [token for token in req_tokens if token in resume_tokens]
        for token in matched_tokens:
            hits.extend(resume_tokens[token])
        coverage = len(matched_tokens) / len(req_tokens) if req_tokens else 0
    else:
        coverage = 1.0

    if not hits:
        return {"requirement": text, "status": "missing", "evidence": "", "weight": requirement["weight"], "coverage": 0}

    # Показываем лучшее предложение с совпадением. Если навык сначала
    # перечислен в списке, но дальше описан в проекте, выбираем описание проекта.
    evidence_options = []
    for start_hit, end_hit in hits:
        left_candidates = [resume.rfind(mark, 0, start_hit) for mark in (".", "!", "?", ";", "\n")]
        start = max(left_candidates) + 1
        right_candidates = [position for mark in (".", "!", "?", ";", "\n")
                             if (position := resume.find(mark, end_hit)) != -1]
        end = min(right_candidates) if right_candidates else len(resume)
        if end <= start:
            start = max(0, start_hit - 100)
            end = min(len(resume), end_hit + 130)
        fragment = re.sub(r"\s+", " ", resume[start:end]).strip()
        evidence_options.append((_evidence_quality(fragment, text), fragment))
    _quality, evidence = max(evidence_options, key=lambda item: item[0])
    has_context = bool(ACTION_WORDS.search(evidence))

    if coverage >= 0.75 and has_context:
        status = "covered"
    elif coverage >= 0.35:
        status = "partial"
    else:
        status = "missing"
        evidence = ""

    return {
        "requirement": text,
        "status": status,
        "evidence": evidence,
        "weight": requirement["weight"],
        "coverage": round(coverage, 2),
    }


def _normalised_quote(value):
    return re.sub(r"\s+", " ", str(value or "").lower().replace("ё", "е")).strip()


def _quote_is_present(source, quote):
    quote_norm = _normalised_quote(quote)
    return bool(quote_norm) and quote_norm in _normalised_quote(source)


def _build_analysis_result(rows, mode, model=None):
    points = {"covered": 1.0, "partial": 0.5, "missing": 0.0}
    denominator = sum(row["weight"] for row in rows)
    score = round(sum(points[row["status"]] * row["weight"] for row in rows) / denominator * 100) if denominator else 0
    summary = {
        "covered": sum(row["status"] == "covered" for row in rows),
        "partial": sum(row["status"] == "partial" for row in rows),
        "missing": sum(row["status"] == "missing" for row in rows),
        "total": len(rows),
    }
    recommendations = []
    for row in rows:
        if row["status"] == "partial":
            recommendations.append({
                "title": f"Раскройте подтверждение: «{row['requirement']}»",
                "text": row.get("reason") or "Совпадение найдено, но контекста недостаточно. Уточните задачу, свою роль, способ применения и результат — только в пределах реального опыта.",
            })
        elif row["status"] == "missing":
            recommendations.append({
                "title": f"Проверьте требование: «{row['requirement']}»",
                "text": row.get("reason") or "В резюме не найдено подтверждения. Если такой опыт есть, добавьте конкретный проект или задачу; не указывайте навык без практического основания.",
            })

    ai_used = mode == "ai"
    return {
        "score": score,
        "requirements": rows,
        "summary": summary,
        "recommendations": recommendations[:10],
        "analysis_mode": mode,
        "analysis_model": model if ai_used else None,
        "score_method": "Закрытое требование даёт 100% своего веса, частичное — 50%, неподтверждённое — 0%. Вес зависит от формулировки требования в вакансии.",
        "notice": (
            "Требования и подтверждения сопоставлены языковой моделью. Цитаты проверены на точное наличие в исходном тексте. "
            "Оценка помогает подготовиться к отклику и не является решением о найме."
            if ai_used else
            "«Не подтверждено» означает отсутствие найденного упоминания, а не отсутствие навыка у кандидата."
        ),
    }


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
    return _build_analysis_result(rows, "ai", api_client.model_name())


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
    return _build_analysis_result(rows, "rules")


MAX_PDF_SIZE = 10 * 1024 * 1024
MAX_MULTIPART_SIZE = 2 * MAX_PDF_SIZE + 128 * 1024


def extract_pdf_text(file_data):
    """Извлекает текстовый слой PDF. Для сканов без OCR вернёт пустую строку."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        reader = PdfReader(BytesIO(file_data), strict=False)
        if getattr(reader, "is_encrypted", False):
            try:
                if not reader.decrypt(""):
                    raise ValueError("PDF защищён паролем. Снимите пароль и загрузите файл снова.")
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("Не удалось открыть PDF с паролем.") from exc
        if len(reader.pages) > 80:
            raise ValueError("В PDF слишком много страниц. Максимум — 80 страниц на документ.")
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n".join(parts).strip()[:2_000_000]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Не удалось прочитать PDF. Проверьте файл и попробуйте другой документ.") from exc


def parse_analysis_multipart(content_type, raw_body):
    """Разбирает форму анализа с текстом и необязательными PDF-вложениями."""
    try:
        message = BytesParser(policy=email_policy).parsebytes(
            ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % content_type).encode("ascii", "strict")
            + raw_body
        )
    except (UnicodeEncodeError, ValueError) as exc:
        raise ValueError("Не удалось прочитать форму загрузки.") from exc
    if not message.is_multipart():
        raise ValueError("Ожидается multipart-форма с текстом или PDF-файлами.")

    fields = {"resume": "", "vacancy": ""}
    field_names = {"resume", "vacancy"}
    file_names = {"resume_pdf": "resume", "vacancy_pdf": "vacancy"}
    documents = {}

    for part in message.iter_parts():
        field_name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        if field_name in field_names and not filename:
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            try:
                fields[field_name] = payload.decode(charset, errors="replace")
            except LookupError:
                fields[field_name] = payload.decode("utf-8", errors="replace")
            continue

        if field_name not in file_names or not filename:
            continue
        safe_name = os.path.basename(str(filename)).strip()[:240]
        file_data = part.get_payload(decode=True) or b""
        if not safe_name.lower().endswith(".pdf") or not file_data.startswith(b"%PDF-"):
            raise ValueError("Загрузите документы в формате PDF.")
        if len(file_data) > MAX_PDF_SIZE:
            raise ValueError("Каждый PDF должен быть не больше 10 МБ.")
        document_type = file_names[field_name]
        documents[document_type] = {
            "file_name": safe_name,
            "file_data": file_data,
            "extracted_text": extract_pdf_text(file_data),
        }

    return fields, documents


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    @staticmethod
    def _is_private_resource(route):
        parts = [part for part in route.split("/") if part]
        if any(part.startswith(".") or part in {"__pycache__", "instance", "data"} for part in parts):
            return True
        private_extensions = (
            ".sqlite", ".sqlite3", ".db", ".py", ".pyc", ".json", ".yaml", ".yml",
            ".toml", ".ini", ".env", ".pem", ".key", ".crt", ".log", ".bak",
        )
        private_names = {"config", "secrets", "credentials", "settings"}
        for part in parts:
            lower = part.lower()
            stem_name, _extension = os.path.splitext(lower)
            if lower.endswith(private_extensions) or stem_name in private_names:
                return True
        return False

    def do_HEAD(self):
        route = unquote(urlparse(self.path).path)
        if self._is_private_resource(route):
            self.send_error(404)
            return
        super().do_HEAD()

    def do_GET(self):
        route = unquote(urlparse(self.path).path)
        # Секреты, исходный код и служебные файлы не должны раздаваться как статика.
        if self._is_private_resource(route):
            self.send_error(404)
            return
        if route == "/api/status":
            self.send_json({
                "api_configured": api_client.is_configured(),
                "provider": "rout.my Responses API",
                "model": api_client.model_name() if api_client.is_configured() else None,
            })
            return
        if route == "/api/tracker/jobs":
            try:
                self.send_json({"jobs": tracker_list_jobs()})
            except RuntimeError as exc:
                self.send_json({"error": str(exc)}, 500)
            return
        job_requirements_match = re.fullmatch(r"/api/tracker/jobs/([a-fA-F0-9]{32})/requirements", route)
        if job_requirements_match:
            try:
                payload = database.get_job_analysis(job_requirements_match.group(1), DATABASE_FILE)
                if payload is None:
                    self.send_json({"error": "Вакансия не найдена."}, 404)
                elif not payload.get("requirements"):
                    self.send_json({
                        "error": "Для этой вакансии пока нет анализа. Откройте «Анализ резюме», выполните анализ её текста и попробуйте снова.",
                        "job": payload.get("job"),
                    }, 404)
                else:
                    self.send_json(payload)
            except Exception:
                self.send_json({"error": "Не удалось загрузить требования вакансии."}, 500)
            return
        document_match = re.fullmatch(
            r"/api/tracker/jobs/([a-fA-F0-9]{32})/documents/(resume|vacancy)", route
        )
        if document_match:
            document = database.get_job_document(document_match.group(1), document_match.group(2), DATABASE_FILE)
            if not document:
                self.send_json({"error": "PDF-документ не найден."}, 404)
                return
            body = document["file_data"]
            safe_ascii = re.sub(r"[^A-Za-z0-9._-]", "_", document["file_name"]) or "document.pdf"
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header(
                "Content-Disposition",
                "inline; filename=\"%s\"; filename*=UTF-8''%s" % (safe_ascii, quote(document["file_name"]))
            )
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        if route == "/api/history":
            try:
                self.send_json(database.list_history(database_file=DATABASE_FILE))
            except Exception:
                self.send_json({"error": "Не удалось загрузить историю."}, 500)
            return
        session_match = re.fullmatch(r"/api/interview/session/([a-fA-F0-9]{32})", route)
        if session_match:
            try:
                self.send_json(INTERVIEW_SESSIONS.get_session_info(session_match.group(1)))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 404)
            return
        super().do_GET()

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        route = urlparse(self.path).path
        if route == "/api/analyze" and self.headers.get("Content-Type", "").lower().startswith("multipart/form-data"):
            self.handle_analysis_upload()
            return
        document_upload_match = re.fullmatch(
            r"/api/tracker/jobs/([a-fA-F0-9]{32})/documents", route
        )
        if document_upload_match:
            self.handle_document_upload(document_upload_match.group(1))
            return
        allowed_routes = {"/api/analyze", "/api/interview/start", "/api/interview/answer", "/api/tracker/jobs"}
        if route not in allowed_routes:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                self.send_json({"error": "Размер запроса пуст или превышает 1 МБ."}, 400)
                return
            data = decode_json_request(self.rfile.read(length))
            if not isinstance(data, dict):
                self.send_json({"error": "Ожидался JSON-объект."}, 400)
                return

            if route == "/api/tracker/jobs":
                try:
                    job = tracker_add_job(
                        data.get("title", ""),
                        data.get("company", ""),
                        data.get("status", "planned"),
                    )
                except ValueError as exc:
                    self.send_json({"error": str(exc)}, 400)
                    return
                self.send_json({"job": job}, 201)
                return

            if route == "/api/analyze":
                self.complete_analysis(str(data.get("resume", "")), str(data.get("vacancy", "")))
                return

            if route == "/api/interview/start":
                requirements = data.get("requirements", [])
                if not isinstance(requirements, list) or not requirements:
                    self.send_json({
                        "error": "Нет требований для тренировки. Сначала выполните анализ вакансии."
                    }, 422)
                    return
                result = INTERVIEW_SESSIONS.start_session(requirements)
                self.send_json(result)
                return

            if route == "/api/interview/answer":
                session_id = str(data.get("session_id", ""))
                answer = str(data.get("answer", ""))
                skip = bool(data.get("skip", False))
                if not skip and len(answer.strip()) < 30:
                    self.send_json({"error": "Ответ должен содержать не менее 30 символов. Можно пропустить вопрос."}, 400)
                    return
                result = INTERVIEW_SESSIONS.submit_answer(session_id, answer, skip=skip)
                self.send_json(result)
                return

        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Некорректный JSON в запросе."
            self.send_json({"error": message or "Некорректный JSON в запросе."}, 400)
        except Exception:
            # Не отдаём пользователю stack trace или внутренние сведения сервера.
            self.send_json({"error": "Не удалось выполнить запрос. Проверьте входные данные и повторите попытку."}, 500)

    def complete_analysis(self, resume, vacancy, uploaded_documents=None):
        """Запускает анализ, сохраняет результат и прикрепляет загруженные PDF к карточке."""
        uploaded_documents = uploaded_documents or {}
        if len(str(resume or "").strip()) < 80:
            self.send_json({"error": "Резюме должно содержать не менее 80 символов. Проверьте текст или загрузите PDF с текстовым слоем."}, 400)
            return
        if len(str(vacancy or "").strip()) < 80:
            self.send_json({"error": "Описание вакансии должно содержать не менее 80 символов. Проверьте текст или загрузите PDF с текстовым слоем."}, 400)
            return

        result = analyze(resume, vacancy)
        if not result.get("error"):
            # Анализ и карточка создаются одной транзакцией: нельзя получить сохранённый
            # анализ без вакансии в трекере или карточку без связанного анализа.
            job_title, job_company = tracker_fields_from_vacancy(vacancy)
            saved, job = database.save_analysis_with_job(
                resume, vacancy, result, job_title, job_company, "planned", DATABASE_FILE
            )
            result["history_id"] = saved["id"]
            result["saved_at"] = saved["created_at"]

            # Если анализ запускался из PDF, исходные документы сохраняются в карточке трекера.
            for document_type, item in uploaded_documents.items():
                database.save_job_document(
                    job["id"], document_type, item["file_name"], item["file_data"],
                    item.get("extracted_text", ""), DATABASE_FILE
                )
            result["tracker_job"] = next(
                (item for item in tracker_list_jobs() if item["id"] == job["id"]), job
            )
            result["tracker_job"]["has_analysis"] = True
        self.send_json(result, 422 if result.get("error") else 200)

    def handle_analysis_upload(self):
        """Принимает текст и/или два PDF, извлекает текст и запускает анализ."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_MULTIPART_SIZE:
                self.send_json({"error": "Размер формы превышает допустимый лимит (до 10 МБ на PDF)."}, 413)
                return
            content_type = self.headers.get("Content-Type", "")
            raw_body = self.rfile.read(length)
            fields, documents = parse_analysis_multipart(content_type, raw_body)

            resume = fields.get("resume", "")
            vacancy = fields.get("vacancy", "")
            # Текст из textarea важнее файла, если пользователь уже заполнил его вручную.
            if len(resume.strip()) < 80 and "resume" in documents:
                resume = documents["resume"].get("extracted_text", "")
            if len(vacancy.strip()) < 80 and "vacancy" in documents:
                vacancy = documents["vacancy"].get("extracted_text", "")

            if len(resume.strip()) < 80 and "resume" in documents and not resume.strip():
                self.send_json({
                    "error": "Не удалось извлечь текст из PDF резюме. Возможно, это скан без текстового слоя. Вставьте текст вручную или загрузите PDF с распознаваемым текстом."
                }, 400)
                return
            if len(vacancy.strip()) < 80 and "vacancy" in documents and not vacancy.strip():
                self.send_json({
                    "error": "Не удалось извлечь текст из PDF вакансии. Возможно, это скан без текстового слоя. Вставьте текст вручную или загрузите PDF с распознаваемым текстом."
                }, 400)
                return

            self.complete_analysis(resume, vacancy, documents)
        except ValueError as exc:
            self.send_json({"error": str(exc) or "Некорректная форма загрузки."}, 400)
        except Exception:
            self.send_json({"error": "Не удалось прочитать PDF или выполнить анализ. Проверьте файлы и повторите попытку."}, 500)

    def handle_document_upload(self, job_id):
        """Принимает multipart/form-data с resume_pdf и/или vacancy_pdf."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_MULTIPART_SIZE:
                self.send_json({"error": "Размер загрузки превышает допустимый лимит (до 10 МБ на PDF)."}, 413)
                return
            content_type = self.headers.get("Content-Type", "")
            if not content_type.lower().startswith("multipart/form-data"):
                self.send_json({"error": "Ожидается загрузка PDF-файлов через форму."}, 415)
                return
            raw_body = self.rfile.read(length)
            message = BytesParser(policy=email_policy).parsebytes(
                ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % content_type).encode("ascii", "strict")
                + raw_body
            )
            if not message.is_multipart():
                self.send_json({"error": "Не удалось прочитать форму загрузки файлов."}, 400)
                return

            field_map = {"resume_pdf": "resume", "vacancy_pdf": "vacancy"}
            parsed_files = {}
            for part in message.iter_parts():
                field_name = part.get_param("name", header="content-disposition")
                if field_name not in field_map or not part.get_filename():
                    continue
                file_name = os.path.basename(part.get_filename()).strip()[:240]
                file_data = part.get_payload(decode=True) or b""
                if not file_name.lower().endswith(".pdf") or not file_data.startswith(b"%PDF-"):
                    self.send_json({"error": "Загрузите файлы в формате PDF."}, 400)
                    return
                if len(file_data) > MAX_PDF_SIZE:
                    self.send_json({"error": "Каждый PDF должен быть не больше 10 МБ."}, 413)
                    return
                document_type = field_map[field_name]
                parsed_files[document_type] = {
                    "file_name": file_name,
                    "file_data": file_data,
                    "extracted_text": extract_pdf_text(file_data),
                }

            if not parsed_files:
                self.send_json({"error": "Выберите PDF резюме или PDF вакансии."}, 400)
                return

            saved_documents = []
            for document_type, item in parsed_files.items():
                saved = database.save_job_document(
                    job_id,
                    document_type,
                    item["file_name"],
                    item["file_data"],
                    item["extracted_text"],
                    DATABASE_FILE,
                )
                if saved is None:
                    self.send_json({"error": "Вакансия не найдена."}, 404)
                    return
                saved_documents.append(saved)

            job = next((item for item in tracker_list_jobs() if item["id"] == job_id), None)
            self.send_json({
                "job": job,
                "documents": saved_documents,
                "notice": "PDF сохранён в базе данных. Извлечённый текст доступен для документов с текстовым слоем.",
            }, 201)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception:
            self.send_json({"error": "Не удалось сохранить PDF. Проверьте файл и повторите загрузку."}, 500)

    def do_PATCH(self):
        route = unquote(urlparse(self.path).path)
        match = re.fullmatch(r"/api/tracker/jobs/([a-fA-F0-9]{32})", route)
        if not match:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 10_000:
                self.send_json({"error": "Некорректный размер запроса."}, 400)
                return
            data = decode_json_request(self.rfile.read(length))
            if not isinstance(data, dict):
                self.send_json({"error": "Ожидался JSON-объект."}, 400)
                return
            try:
                if "title" in data or "company" in data:
                    current = next((item for item in tracker_list_jobs() if item["id"] == match.group(1)), None)
                    if current is None:
                        self.send_json({"error": "Вакансия не найдена."}, 404)
                        return
                    job = tracker_update_job(
                        match.group(1),
                        data.get("title", current["title"]),
                        data.get("company", current["company"]),
                        data.get("status", current["status"]),
                    )
                else:
                    job = tracker_move_job(match.group(1), data.get("status"))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            if job is None:
                self.send_json({"error": "Вакансия не найдена."}, 404)
                return
            self.send_json({"job": job})
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "Некорректный JSON в запросе."}, 400)
        except RuntimeError as exc:
            self.send_json({"error": str(exc)}, 500)
        except Exception:
            self.send_json({"error": "Не удалось сохранить данные в базе. Повторите попытку."}, 500)

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))


if __name__ == "__main__":
    backfill_analysis_job_links()
    print("Fitly запущен: http://127.0.0.1:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
