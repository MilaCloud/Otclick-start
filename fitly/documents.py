"""PDF-документы: извлечение текста и разбор multipart-форм загрузки."""
import os
from email.parser import BytesParser
from email.policy import default as email_policy
from io import BytesIO

from .config import MAX_PDF_PAGES, MAX_PDF_SIZE

# Имя поля формы с файлом -> тип документа в базе.
PDF_FIELDS = {"resume_pdf": "resume", "vacancy_pdf": "vacancy"}


class DocumentError(ValueError):
    """Ошибка входного документа. status подсказывает HTTP-код ответа."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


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
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("В PDF слишком много страниц. Максимум — %d страниц на документ." % MAX_PDF_PAGES)
        parts = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(parts).strip()[:2_000_000]
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Не удалось прочитать PDF. Проверьте файл и попробуйте другой документ.") from exc


def parse_multipart(content_type, raw_body, text_fields=()):
    """Разбирает multipart-форму: текстовые поля и PDF из полей resume_pdf / vacancy_pdf.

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
        safe_name = os.path.basename(str(filename)).strip()[:240]
        file_data = part.get_payload(decode=True) or b""
        if not safe_name.lower().endswith(".pdf") or not file_data.startswith(b"%PDF-"):
            raise DocumentError("Загрузите документы в формате PDF.")
        if len(file_data) > MAX_PDF_SIZE:
            raise DocumentError("Каждый PDF должен быть не больше 10 МБ.", status=413)
        documents[PDF_FIELDS[field_name]] = {
            "file_name": safe_name,
            "file_data": file_data,
            "extracted_text": extract_pdf_text(file_data),
        }
    return fields, documents
