import io
import logging
import os
import uuid
from contextlib import contextmanager

from django.core.files.storage import default_storage

logger = logging.getLogger(__name__)


def save_import_file(file_obj, company_id) -> str:
    """Зберігає завантажений CSV-файл у default_storage (Azure Blob Storage або локальний fallback).

    Формує ізольований шлях uploads/<company_id>/<uuid>_<filename> і повертає збережений шлях/ім'я blob.
    """
    safe_name = os.path.basename(file_obj.name)
    blob_path = f"uploads/{company_id}/{uuid.uuid4()}_{safe_name}"
    return default_storage.save(blob_path, file_obj)


@contextmanager
def open_import_file(file_path: str):
    """Відкриває файл із default_storage один раз (щоб уникнути повторного завантаження з Azure) і обгортає у TextIOWrapper."""
    raw_file = default_storage.open(file_path, mode='rb')
    text_file = io.TextIOWrapper(raw_file, encoding='utf-8-sig', newline='')
    try:
        yield text_file
    finally:
        # Від'єднуємо бінарний потік перед закриттям, щоб уникнути подвійного close()
        text_file.detach()
        raw_file.close()


def delete_import_file(file_path: str) -> None:
    """Безпечно видаляє файл із default_storage; помилки очищення лише логуються."""
    if not file_path:
        return
    try:
        if default_storage.exists(file_path):
            default_storage.delete(file_path)
    except Exception:
        logger.exception("Не вдалося видалити тимчасовий файл імпорту: %s", file_path)
