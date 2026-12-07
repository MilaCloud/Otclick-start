#!/usr/bin/env python3
"""Точка входа: python app.py → http://127.0.0.1:8000

Вся логика лежит в пакете fitly/, здесь только запуск.
"""
from fitly import config
from fitly.context import AppContext
from fitly.tracker import backfill_analysis_job_links
from fitly.web import create_server


def main():
    context = AppContext.create(config.DEFAULT_DATABASE_FILE, config.LEGACY_TRACKER_FILE)
    backfill_analysis_job_links(context.database_file)
    server = create_server(context, config.HOST, config.PORT)
    print("Fitly запущен: http://%s:%s" % (config.HOST, config.PORT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
