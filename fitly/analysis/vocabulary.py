"""Словари навыков и регулярные выражения для разбора вакансий и резюме."""
import re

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
