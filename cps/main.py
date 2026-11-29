# GhoLib – Personal Books, Movies & Kindle Library
# SPDX-License-Identifier: GPL-3.0-or-later

import sys

from flask import request

from . import create_app, limiter
from .jinjia import jinjia


def request_username():
    return request.authorization.username


def main():
    app = create_app()

    from . import web_server
    from .error_handler import init_errorhandler
    from .gdrive import gdrive
    from .media.links import library_links
    from .media_api.routes import media_api
    from .opds import opds
    from .search_metadata import meta
    from .spa.routes import spa
    from .web import web

    init_errorhandler()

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
    success = web_server.start()
    sys.exit(0 if success else 1)
