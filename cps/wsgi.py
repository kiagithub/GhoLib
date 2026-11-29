# GhoLib – Personal Books, Movies & Kindle Library
# SPDX-License-Identifier: GPL-3.0-or-later

"""WSGI application factory for Gunicorn (multi-threaded gthread worker)."""

from __future__ import annotations

import sys

from . import create_app, limiter
from .jinjia import jinjia
from .main import request_username


def build_wsgi_app():
    saved_argv = sys.argv
    try:
        sys.argv = ["cps.py"]
        app = create_app()
    finally:
        sys.argv = saved_argv

    from .error_handler import init_errorhandler
    from .gdrive import gdrive
    from .media.links import library_links
    from .media_api.routes import media_api
    from .opds import opds
    from .search_metadata import meta
    from .spa.routes import spa
    from .web import web

    init_errorhandler()

    # Register GhoLib SPA first so /, /login, /logout, /app/*, and /api/v2/* own the UI.
    # `web` remains mounted strictly for binary/reader endpoints (/cover, /download, /read).
    for bp in (
        spa,
        opds,
        gdrive,
        meta,
        media_api,
        jinjia,
        web,
    ):
        app.register_blueprint(bp)

    if limiter is not None:
        limiter.limit("3/minute", key_func=request_username)(opds)

    app.context_processor(lambda: {"library_links": library_links()})
    return app


application = build_wsgi_app()
