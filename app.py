#!/usr/bin/env python3
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse
import json, re, os, html

ROOT = os.path.dirname(os.path.abspath(__file__))

# Название навыка и варианты написания
SKILLS = {
    "Python": ["python", "питон"],
    "SQL": ["sql", "структурированн.* язык запросов"],
    "PostgreSQL": ["postgresql", "postgres", "постгрес"],
    "MySQL": ["mysql"],
    "Java": [r"\bjava\b"],
    "JavaScript": ["javascript", "js"],
    "TypeScript": ["typescript", "ts"],
    "C++": [r"\bc\+\+\b", "си\\+\\+"],
    "C#": [r"\bc#\b", "c sharp"],
    "HTML/CSS": ["html", "css"],
    "Git": [r"\bgit\b", "гит"],
    "Docker": [r"\bdocker\b", "докер", "контейнеризац"],
    "Kubernetes": ["kubernetes", "k8s", "кубернетес"],
    "Linux": [r"\blinux\b", "линукс"],
    "Apache Airflow": ["apache airflow", r"\bairflow\b"],
    "ETL": [r"\betl\b", "извлечения.*преобразования.*загрузки"],
    "Excel": ["excel", "эксель"],
    "Power BI": ["power bi"],
    "Tableau": ["tableau"],
    "Анализ данных": ["анализ данных", "аналитик.*данных", "data analysis"],
    "Машинное обучение": ["машинн.*обуч", "machine learning", r"\bml\b"],
    "REST API": ["rest api", "restful", "разработка api"],
    "Тестирование": ["тестирован", "qa", "автоматизац.*тест"],
    "Командная работа": ["командн.*работ", "работ.*команд", "teamwork"],
    "Коммуникация": ["коммуникац", "делов.*общен", "communication"],
    "Английский язык": ["английск.*язык", "english", "английский b[12]"],
    "Высшее образование": ["высш.*образован", "бакалавр", "магистр", "университет"],
    "Управление проектами": ["управлен.*проект", "project management", "scrum", "kanban"],
}

def norm(text):
    return re.sub(r"\s+", " ", text.lower().replace("ё", "е")).strip()

def has_term(text, patterns):
    text = norm(text)
    return any(re.search(p, text, re.I) for p in patterns)

def extract_requirements(vacancy):
    """Извлекает известные навыки и требования из строк списков вакансии."""
    v = norm(vacancy)
    found = []
    for name, aliases in SKILLS.items():
        if has_term(v, [re.escape(name.lower())] + aliases):
            found.append(name)

    # Дополнительно извлекаем короткие пункты требований, если они не попали в словарь.
    lines = [re.sub(r"^[\s•*—–\-\\d.)]+", "", line).strip() for line in vacancy.splitlines()]
    section = False
    for line in lines:
        low = norm(line)
        if re.search(r"(требован|навык|компетенц|обязанност|мы ожидаем|must have|requirements)", low):
            section = True
        if section and 3 <= len(line) <= 90 and not re.search(r"[:.]$", line):
            candidate = line.strip(" ;,")
            if candidate and not has_term(candidate, [r"^(требования|навыки|обязанности|мы предлагаем)$"]):
                if not any(norm(x) == norm(candidate) for x in found):
                    # Не дублируем общие заголовки и длинные предложения.
                    if len(candidate.split()) <= 9 and not re.search(r"(требован|обязанност|мы предлагаем)", norm(candidate)):
                        found.append(candidate)
    # Уникальность, сохраняя порядок.
    result, seen = [], set()
    for item in found:
        key = norm(item)
        if key not in seen:
            result.append(item); seen.add(key)
    return result

def analyze(resume, vacancy):
    requirements = extract_requirements(vacancy)
    if not requirements:
        return {"error": "Не удалось автоматически выделить требования. Добавьте в вакансию отдельный список навыков или требований."}

    r = norm(resume)
    rows, points, total = [], 0, 0
    recommendations = []
    for req in requirements:
        aliases = SKILLS.get(req, [re.escape(norm(req))])
        present = has_term(r, [re.escape(norm(req))] + aliases)
        weight = 2 if has_term(norm(vacancy), [r"обязательн", r"уверенн", r"требуется", r"must"]) else 1
        # Статус зависит от контекста: одного перечисления навыка обычно недостаточно для полного подтверждения.
        evidence = ""
        if present:
            patterns = [re.escape(norm(req))] + aliases
            match = None
            for pat in patterns:
                match = re.search(pat, r, re.I)
                if match: break
            if match:
                start, end = max(0, match.start()-90), min(len(resume), match.end()+130)
                evidence = resume[start:end].strip()
            action_context = has_term(evidence, [
                r"использ", r"разработ", r"создал", r"создан", r"работал", r"примен", r"настро", r"внедрил",
                r"проект", r"опыт", r"писал", r"реализ", r"участв", r"managed", r"built", r"used"
            ])
            detailed = len(norm(evidence)) > len(norm(req)) + 45
            status = "covered" if action_context and detailed else "partial"
            score = 1 if status == "covered" else 0.5
        else:
            status, score = "missing", 0
        points += score * weight; total += weight
        rows.append({"requirement": req, "status": status, "evidence": evidence})
        if status == "partial":
            recommendations.append({
                "title": f"Раскройте опыт с «{req}»",
                "text": "Навык упомянут, но контекст применения недостаточно конкретен. Добавьте задачу, вашу роль и результат — только если это соответствует реальному опыту."
            })
        elif status == "missing":
            recommendations.append({
                "title": f"Подтвердите требование «{req}»",
                "text": "В резюме не найдено явного подтверждения. Если опыт есть, добавьте соответствующий проект или задачу. Не указывайте навык без практического основания."
            })
    score = round(points / total * 100) if total else 0
    covered = sum(1 for x in rows if x["status"] == "covered")
    partial = sum(1 for x in rows if x["status"] == "partial")
    missing = sum(1 for x in rows if x["status"] == "missing")
    return {
        "score": score, "requirements": rows,
        "summary": {"covered": covered, "partial": partial, "missing": missing, "total": len(rows)},
        "recommendations": recommendations[:8],
        "notice": "Оценка основана на текстовых совпадениях и контексте. «Не подтверждено» означает отсутствие найденного упоминания, а не отсутствие навыка у кандидата."
    }

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def do_POST(self):
        if urlparse(self.path).path != "/api/analyze":
            self.send_error(404); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1_000_000:
                self.send_error(413); return
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            resume, vacancy = str(data.get("resume", "")), str(data.get("vacancy", ""))
            if len(resume.strip()) < 80 or len(vacancy.strip()) < 80:
                result = {"error": "Резюме и вакансия должны содержать не менее 80 символов."}
            else:
                result = analyze(resume, vacancy)
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); self.wfile.write(body)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self.send_error(400, "Некорректный JSON")

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))

if __name__ == "__main__":
    print("Fitly запущен: http://127.0.0.1:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
