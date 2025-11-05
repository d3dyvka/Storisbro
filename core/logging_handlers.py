import logging
import threading
import json
import sys
from django.db import connections, DEFAULT_DB_ALIAS, transaction, close_old_connections
from django.utils import timezone

_thread_local = threading.local()

class DBLogHandler(logging.Handler):
    def __init__(self, level=logging.NOTSET, using=None, table_name="communities_errors"):
        super().__init__(level)
        self.using = using or DEFAULT_DB_ALIAS
        self.table = table_name

    def emit(self, record):
        # Avoid recursion / re-entrancy
        if getattr(_thread_local, "in_db_log_handler", False):
            return

        try:
            _thread_local.in_db_log_handler = True
            # Запускаем синхронную работу в отдельном потоке (daemon — не блокирует завершение процесса)
            t = threading.Thread(target=self._emit_sync, args=(record,), daemon=True)
            t.start()
        except Exception:
            # Последний вариант — пишем в stderr, чтобы не зациклиться в логгере
            try:
                print("DBLogHandler.emit failed to start thread", file=sys.stderr)
            except Exception:
                pass
        finally:
            _thread_local.in_db_log_handler = False

    def _emit_sync(self, record):
        """
        Выполняется в отдельном потоке — тут можно безопасно использовать transaction.atomic и cursor.
        """
        # Предохраняем от рекурсии в этом же потоке
        if getattr(_thread_local, "in_db_log_handler_sync", False):
            return

        try:
            _thread_local.in_db_log_handler_sync = True

            # ensure this thread has fresh DB state
            try:
                close_old_connections()
            except Exception:
                # не критично — продолжим
                pass

            # Prepare data
            created_at = timezone.now()
            level = record.levelname
            logger_name = record.name
            pathname = getattr(record, "pathname", None)
            func_name = getattr(record, "funcName", None)
            lineno = getattr(record, "lineno", None)

            # Formatted message
            try:
                message = self.format(record)
            except Exception:
                # Fallback to simple conversion
                message = str(getattr(record, "msg", ""))

            # Extra data (safe serialization)
            extra = {}
            try:
                for k in ('args', 'exc_info', 'stack_info', 'process', 'processName', 'thread', 'threadName'):
                    v = getattr(record, k, None)
                    if v is not None:
                        try:
                            json.dumps(v)
                            extra[k] = v
                        except Exception:
                            extra[k] = str(v)
            except Exception:
                extra = {"note": "failed to collect extras"}

            # Insert via raw SQL to avoid ORM operations generating extra log records.
            sql = f"""
                INSERT INTO {self.table}
                (level, logger, message, pathname, func_name, lineno, created_at, extra)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """

            try:
                with transaction.atomic(using=self.using):
                    with connections[self.using].cursor() as cursor:
                        cursor.execute(sql, [
                            level,
                            logger_name,
                            message,
                            pathname,
                            func_name,
                            lineno,
                            created_at,
                            json.dumps(extra, default=str)
                        ])
            except Exception as db_exc:
                # Если вставка упала — безопасно пишем в stderr и в отдельный логгер,
                # который не должен быть привязан к DBLogHandler (во избежание рекурсии).
                try:
                    stderr_logger = logging.getLogger("stderr_logger")
                    # Рекомендуется в конфиге логирования настроить "stderr_logger" на вывод в StreamHandler(sys.stderr),
                    # и убедиться, что он НЕ использует DBLogHandler.
                    stderr_logger.error("DBLogHandler failed to write log to DB: %s", db_exc, exc_info=True)
                except Exception:
                    try:
                        print("DBLogHandler failed to write log to DB: %s" % db_exc, file=sys.stderr)
                    except Exception:
                        pass

        finally:
            # Закрываем/очищаем соединение, созданное в этом потоке
            try:
                conn = connections.get(self.using)
                if conn:
                    conn.close()
            except Exception:
                pass

            _thread_local.in_db_log_handler_sync = False
