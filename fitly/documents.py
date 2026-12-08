"""Документы: извлечение текста из PDF и DOCX, разбор multipart-форм загрузки."""
import logging
import os
import re
import threading
import zipfile
from email.parser import BytesParser
from email.policy import default as email_policy
from io import BytesIO
from xml.etree import ElementTree

from .config import MAX_DOCX_XML_SIZE, MAX_PDF_PAGES, MAX_PDF_SIZE, PDF_PARSE_TIMEOUT

logger = logging.getLogger(__name__)

# Имя поля формы с файлом -> тип документа в базе.
PDF_FIELDS = {"resume_pdf": "resume", "vacancy_pdf": "vacancy"}
MAX_EXTRACTED_TEXT = 2_000_000
# Одновременно разбирается не больше двух документов: тяжёлый PDF не займёт все потоки.
_PARSE_SLOTS = threading.BoundedSemaphore(2)
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(ValueError):
    """Ошибка входного документа. status подсказывает HTTP-код ответа."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _run_with_timeout(func, file_data, timeout):
    """Запускает разбор в отдельном потоке и не ждёт дольше timeout секунд.

    Зависший поток нельзя прервать, но запрос сразу получает понятную ошибку,
    а число одновременных разборов ограничено _PARSE_SLOTS.
    """
    if not _PARSE_SLOTS.acquire(timeout=timeout):
        raise DocumentError("Сервер занят разбором других документов. Повторите через минуту.", status=503)
    outcome = {}

    def worker():
        try:
            outcome["value"] = func(file_data)
        except BaseException as exc:  # передаём ошибку в поток запроса
            outcome["error"] = exc
        finally:
            _PARSE_SLOTS.release()

    thread = threading.Thread(target=worker, name="fitly-doc-parse", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        logger.warning("Разбор документа не уложился в %s с", timeout)
        raise DocumentError("Документ слишком сложный: не удалось прочитать его за %d с." % timeout, status=413)
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value", "")


def extract_pdf_text(file_data):
    """Извлекает текстовый слой PDF с ограничением по времени."""
    return _run_with_timeout(_extract_pdf_text, file_data, PDF_PARSE_TIMEOUT)


def _extract_pdf_text(file_data):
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
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("В PDF слишком много страниц. Максимум — %d страниц на документ." % MAX_PDF_PAGES)
        # Число страниц проверено до разбора содержимого; текст копим с пределом.
        parts, total = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            parts.append(text)
            total += len(text)
            if total >= MAX_EXTRACTED_TEXT:
                break
        return "\n".join(parts).strip()[:MAX_EXTRACTED_TEXT]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Не удалось прочитать PDF. Проверьте файл и попробуйте другой документ.") from exc


def extract_docx_text(file_data):
    """Текст из DOCX (Word 2007+) средствами стандартной библиотеки: абзацы word/document.xml."""
    return _run_with_timeout(_extract_docx_text, file_data, PDF_PARSE_TIMEOUT)


def _extract_docx_text(file_data):
    try:
        with zipfile.ZipFile(BytesIO(file_data)) as archive:
            info = archive.getinfo("word/document.xml")
            # Защита от zip-бомбы: смотрим заявленный размер до распаковки.
            if info.file_size > MAX_DOCX_XML_SIZE:
                raise ValueError("DOCX слишком большой. Сохраните резюме короче или в PDF.")
            xml_data = archive.read(info)
    except ValueError:
        raise
    except (KeyError, zipfile.BadZipFile, OSError) as exc:
        raise ValueError("Не удалось прочитать DOCX. Проверьте файл или сохраните его в PDF.") from exc
    if b"<!DOCTYPE" in xml_data[:4096] or b"<!ENTITY" in xml_data:
        raise ValueError("DOCX содержит недопустимые элементы. Сохраните его в PDF.")
    try:
        root = ElementTree.fromstring(xml_data)
    except ElementTree.ParseError as exc:
        raise ValueError("Не удалось прочитать DOCX. Проверьте файл или сохраните его в PDF.") from exc
    paragraphs = []
    for paragraph in root.iter(WORD_NS + "p"):
        pieces = []
        for node in paragraph.iter():
            if node.tag == WORD_NS + "t" and node.text:
                pieces.append(node.text)
            elif node.tag in (WORD_NS + "tab",):
                pieces.append("\t")
            elif node.tag in (WORD_NS + "br", WORD_NS + "cr"):
                pieces.append("\n")
        paragraphs.append("".join(pieces))
    text = "\n".join(paragraphs)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_EXTRACTED_TEXT]


def parse_multipart(content_type, raw_body, text_fields=(), allow_docx=True):
    """Разбирает multipart-форму: текстовые поля и PDF (или DOCX) из полей resume_pdf / vacancy_pdf.

    DOCX принимается только для анализа (allow_docx=True): из него берётся текст,
    а в карточку трекера прикрепляются только PDF.

    Возвращает (fields, documents), где documents[тип] =
    {"file_name", "file_data", "extracted_text"}.
    """
    try:
        message = BytesParser(policy=email_policy).parsebytes(
            ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % content_type).encode("ascii", "strict")
            + raw_body
        )
    except (UnicodeEncodeError, ValueError) as exc:
        raise DocumentError("Не удалось прочитать форму загрузки.") from exc
    if not message.is_multipart():
        raise DocumentError("Ожидается multipart-форма с текстом или PDF-файлами.")

    fields = {name: "" for name in text_fields}
    documents = {}
    for part in message.iter_parts():
        field_name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        if field_name in fields and not filename:
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            try:
                fields[field_name] = payload.decode(charset, errors="replace")
            except LookupError:
                fields[field_name] = payload.decode("utf-8", errors="replace")
            continue

        if field_name not in PDF_FIELDS or not filename:
            continue
        safe_name = os.path.basename(str(filename).replace("\\", "/")).strip()[:240]
        file_data = part.get_payload(decode=True) or b""
        if len(file_data) > MAX_PDF_SIZE:
            raise DocumentError("Каждый файл должен быть не больше 10 МБ.", status=413)
        lower_name = safe_name.lower()
        if lower_name.endswith(".pdf") and file_data.startswith(b"%PDF-"):
            extracted = extract_pdf_text(file_data)
        elif allow_docx and lower_name.endswith(".docx") and file_data.startswith(b"PK"):
            extracted = extract_docx_text(file_data)
        elif allow_docx:
            raise DocumentError("Загрузите документы в формате PDF или DOCX.")
        else:
            raise DocumentError("Загрузите документы в формате PDF.")
        documents[PDF_FIELDS[field_name]] = {
            "file_name": safe_name,
            "file_data": file_data,
            "extracted_text": extracted,
        }
    return fields, documents


def normalize_input_text(text):
    """Приводит текст из textarea и из PDF/DOCX к одному виду перед анализом и сохранением.

    Единые переводы строк, без управляющих символов, мягких переносов и неразрывных
    пробелов, без лишних пустых строк. Если весь текст случайно вставлен дважды подряд
    (A + A), остаётся одна копия.
    """
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    value = value.replace("\u00a0", " ").replace("\u00ad", "").replace("\ufeff", "")
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)
    value = "\n".join(line.rstrip() for line in value.split("\n"))
    value = re.sub(r"\n{3,}", "\n\n", value).strip()
    return _drop_whole_repeat(value)


def _drop_whole_repeat(value):
    flat = re.sub(r"\s+", " ", value).strip()
    if len(flat) < 2:
        return value
    half = len(flat) // 2
    for cut in (half, half + 1, half - 1):
        first, second = flat[:cut].strip(), flat[cut:].strip()
        if first and first == second:
            # Возвращаем первую копию в исходном виде (с переводами строк).
            words = first.split()
            pattern = r"\s+".join(re.escape(word) for word in words)
            match = re.match(r"\s*" + pattern, value)
            return match.group(0).strip() if match else first
    return value


def resolve_input_text(typed_text, document):
    """Выбирает ОДИН источник текста: поле ввода или файл, без склейки.

    Заполненное поле (не короче MIN_TEXT_LENGTH) важнее файла — прежний контракт API;
    иначе берётся текст файла. Оба варианта проходят одну нормализацию.
    Возвращает (text, source), source — "file" или "text".
    """
    from .config import MIN_TEXT_LENGTH

    typed = normalize_input_text(typed_text)
    if document is not None and len(typed) < MIN_TEXT_LENGTH:
        return normalize_input_text(document.get("extracted_text", "")), "file"
    return typed, "text"
