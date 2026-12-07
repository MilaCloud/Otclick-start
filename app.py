#!/usr/bin/env python3
"""Точка входа: python app.py → http://127.0.0.1:8000

Вся логика лежит в пакете fitly/, здесь только запуск.
"""
import logging

from fitly import config
from fitly.context import AppContext
from fitly.logging_setup import setup_logging
from fitly.tracker import backfill_analysis_job_links
from fitly.web import create_server

logger = logging.getLogger("fitly")


def main():
    setup_logging(config.LOG_LEVEL)
    context = AppContext.create(config.DEFAULT_DATABASE_FILE, config.LEGACY_TRACKER_FILE)
    backfill_analysis_job_links(context.database_file)
    server = create_server(context, config.HOST, config.PORT)
    logger.info("Fitly запущен: http://%s:%s", config.HOST, config.PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Остановка по Ctrl+C")
    finally:
        server.server_close()
        logger.info("Сервер остановлен")


if __name__ == "__main__":
    main()
