#!/usr/bin/env python3
"""Локальный сервер Fitly: извлечение требований и сопоставление с резюме."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import unquote, urlparse
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from interview import InterviewSessionManager
import api_client

ROOT = os.path.dirname(os.path.abspath(__file__))
INTERVIEW_SESSIONS = InterviewSessionManager()
TRACKER_DATA_FILE = os.path.join(ROOT, "data", "tracker_jobs.json")
TRACKER_LOCK = threading.RLock()
TRACKER_STATUSES = {"planned", "sent", "interview", "result"}


def _tracker_read_unlocked():
    """Читает сохранённые карточки трекера; при первом запуске возвращает пустой список."""
    if not os.path.exists(TRACKER_DATA_FILE):
        return []
    try:
        with open(TRACKER_DATA_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, list) else []
    except (OSError, json.JSONDecodeError):
        raise RuntimeError("Не удалось прочитать сохранённые вакансии трекера.")


def _tracker_write_unlocked(jobs):
    directory = os.path.dirname(TRACKER_DATA_FILE)
    os.makedirs(directory, exist_ok=True)
    temporary = TRACKER_DATA_FILE + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(jobs, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, TRACKER_DATA_FILE)


def tracker_list_jobs():
    with TRACKER_LOCK:
        return _tracker_read_unlocked()


def tracker_add_job(title, company, status):
    title = str(title).strip()
    company = str(company).strip()
    if not title or not company:
        raise ValueError("Укажите должность и компанию.")
    if status not in TRACKER_STATUSES:
        raise ValueError("Выбрана неизвестная категория вакансии.")
    now = datetime.now(timezone.utc).isoformat()
    job = {
        "id": uuid.uuid4().hex,
        "title": title[:160],
        "company": company[:160],
        "status": status,
        "created_at": now,
        "updated_at": now,
    }
    with TRACKER_LOCK:
        jobs = _tracker_read_unlocked()
        jobs.insert(0, job)
        _tracker_write_unlocked(jobs)
    return job


def tracker_move_job(job_id, status):
    if status not in TRACKER_STATUSES:
        raise ValueError("Выбрана неизвестная категория вакансии.")
    with TRACKER_LOCK:
        jobs = _tracker_read_unlocked()
        for job in jobs:
            if str(job.get("id")) == job_id:
                job["status"] = status
                job["updated_at"] = datetime.now(timezone.utc).isoformat()
                _tracker_write_unlocked(jobs)
                return job
    return None

# Словарь используется только для распознавания вариантов написания одного навыка.
# Список требований всегда формируется из конкретного текста вакансии.
SKILLS = {
    "Python": [r"\bpython\b", r"питон"],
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

WORD_RE = re.compile(r"[a-zа-яё][a-zа-яё0-9+#.]*", re.I)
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


def split_requirement_line(value):
    """Разделяет перечисления в одной строке, сохраняя формулировку пунктов."""
    value = BULLET_PREFIX.sub("", value).strip().strip(";,. ")
    if not value:
        return []
    chunks = re.split(
        r"\s*(?:;|\||•|●)\s*|\s*,\s*|(?<=[.!?])\s+|\s+(?:и|and)\s+",
        value, flags=re.I
    )
    chunks = [part.strip(" .;,:–—-") for part in chunks if part.strip(" .;,:–—-")]
    # Если деление дало слишком много обрывков, оставляем цельную исходную формулировку.
    if len(chunks) > 1 and any(len(part) < 2 for part in chunks):
        return [value]
    return chunks or [value]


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
    matches = []
    for _name, aliases in SKILLS.items():
        if has_term(requirement, aliases):
            matches.extend(aliases)
    # Уникальные шаблоны сохраняют порядок и позволяют распознавать синонимы.
    return list(dict.fromkeys(matches))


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
        evidence_options.append((bool(ACTION_WORDS.search(fragment)), len(fragment), fragment))
    _has_context, _length, evidence = max(evidence_options, key=lambda item: (item[0], item[1]))
    has_context = _has_context

    if coverage >= 0.75 and has_context:
        status = "covered"
    elif coverage >= 0.35 or hits:
        status = "partial"
    else:
        status = "missing"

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
            "ИИ API не настроен: использован локальный резервный анализ по словам и контексту. «Не подтверждено» означает отсутствие найденного упоминания, а не отсутствие навыка у кандидата."
        ),
    }


def analyze_with_ai(resume, vacancy):
    instructions = """Ты — эксперт по анализу резюме. Сопоставь резюме и вакансию строго по текстам.
Верни только JSON-объект с ключом requirements — массивом объектов.
Каждый объект: text (короткое понятное название требования), source_quote (дословная непрерывная цитата из вакансии, подтверждающая, что это именно требование к кандидату), importance (required, preferred или normal), status (covered, partial или missing), evidence_quote (дословная непрерывная цитата из резюме либо пустая строка), reason (краткое объяснение на русском).
Извлекай только требования к кандидату: навыки, опыт, знания, образование, языки, инструменты и компетенции. Не превращай обязанности работодателя, описание компании, условия или преимущества вакансии в требования. Не добавляй знаний и технологий, которых нет в вакансии. Не объединяй несвязанные требования. Сохраняй важные условия, например уровень опыта или владение конкретной технологией.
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
        importance = str(item.get("importance") or "normal").lower()
        if importance not in weights:
            importance = "normal"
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


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def do_GET(self):
        route = unquote(urlparse(self.path).path)
        # Секреты и служебные файлы не должны раздаваться как статические ресурсы.
        parts = [part for part in route.split("/") if part]
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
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
        allowed_routes = {"/api/analyze", "/api/interview/start", "/api/interview/answer", "/api/tracker/jobs"}
        if route not in allowed_routes:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                self.send_json({"error": "Размер запроса пуст или превышает 1 МБ."}, 400)
                return
            data = json.loads(self.rfile.read(length).decode("utf-8"))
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
                resume = str(data.get("resume", ""))
                vacancy = str(data.get("vacancy", ""))
                if len(resume.strip()) < 80 or len(vacancy.strip()) < 80:
                    self.send_json({"error": "Резюме и вакансия должны содержать не менее 80 символов."}, 400)
                    return
                result = analyze(resume, vacancy)
                self.send_json(result, 422 if result.get("error") else 200)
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
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                self.send_json({"error": "Ожидался JSON-объект."}, 400)
                return
            try:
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

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))


if __name__ == "__main__":
    print("Fitly запущен: http://127.0.0.1:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
