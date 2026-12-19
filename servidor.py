"""
Servidor de produção para Windows (waitress).

    python servidor.py

Host, porta e threads vêm do .env (SERVER_HOST, SERVER_PORT, SERVER_THREADS).
No Linux, prefira o gunicorn (veja o README).
"""

import os

from decouple import config

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def main():
    from django.conf import settings
    from waitress import serve

    from config.wsgi import application

    if settings.DEBUG:
        print("ATENÇÃO: DEBUG=True. Em produção defina DEBUG=False no .env.")

    host = config("SERVER_HOST", default="0.0.0.0")
    port = config("SERVER_PORT", default=8000, cast=int)
    threads = config("SERVER_THREADS", default=8, cast=int)
    print(f"Real Box em http://{host}:{port}/ ({threads} threads). Ctrl+C para parar.")
    serve(application, host=host, port=port, threads=threads, ident="RealBox")


if __name__ == "__main__":
    main()
