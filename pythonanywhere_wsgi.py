"""Create the ASGI event loop in the serving worker, after uWSGI forks."""
import os
from threading import Lock

from a2wsgi import ASGIMiddleware

from backend.main import app

_worker_lock = Lock()
_worker_pid = None
_worker_app = None


def application(environ, start_response):
    global _worker_pid, _worker_app
    pid = os.getpid()
    if _worker_pid != pid:
        with _worker_lock:
            if _worker_pid != pid:
                _worker_app = ASGIMiddleware(app)
                _worker_pid = pid
    return _worker_app(environ, start_response)
