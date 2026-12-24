"""نقطه اجرای سوختینو روی cPanel (Passenger). برنامه ASGI است و با a2wsgi به WSGI تبدیل می‌شود."""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_lock = threading.Lock()
_wsgi = None
_pid = None


def _build():
    from a2wsgi import ASGIMiddleware
    from app.main import app, startup_maintenance_due_notifications

    # Passenger رویداد startup را اجرا نمی‌کند؛ دستی صدا زده می‌شود
    try:
        startup_maintenance_due_notifications()
    except Exception as error:
        print("startup task failed:", error, file=sys.stderr)
    return ASGIMiddleware(app)


def application(environ, start_response):
    # ساخت تنبل در هر پردازه؛ ساخت هنگام import باعث گیر کردن درخواست‌ها پس از fork می‌شود
    global _wsgi, _pid
    if _pid != os.getpid():
        with _lock:
            if _pid != os.getpid():
                _wsgi = _build()
                _pid = os.getpid()
    return _wsgi(environ, start_response)
