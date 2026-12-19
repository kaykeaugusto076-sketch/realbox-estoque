"""
Backup do banco SQLite (versão portátil).

Usa a API de backup do próprio SQLite: a cópia é consistente mesmo com o
sistema em uso. Gera BACKUP_DIR/realbox_AAAAMMDD_HHMMSS.sqlite3 e apaga os
backups mais antigos que BACKUP_RETENCAO_DIAS (padrão 30).

Para PostgreSQL, use scripts\\backup.ps1 (pg_dump).

    python manage.py backup_banco
"""

import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from decouple import config
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

PREFIXO = "realbox_"


class Command(BaseCommand):
    help = "Faz backup do banco SQLite (versão portátil) e apaga os backups antigos."

    def add_arguments(self, parser):
        parser.add_argument("--pasta", help="Pasta dos backups (padrão: BACKUP_DIR do .env ou 'backups').")
        parser.add_argument("--dias", type=int, help="Dias de retenção (padrão: BACKUP_RETENCAO_DIAS ou 30).")

    def handle(self, *args, pasta=None, dias=None, **options):
        if connection.vendor != "sqlite":
            raise CommandError("Este comando é para a versão portátil (SQLite). "
                               "Para PostgreSQL use scripts\\backup.ps1.")

        destino = Path(pasta or config("BACKUP_DIR", default="backups"))
        if not destino.is_absolute():
            destino = (settings.BASE_DIR / destino).resolve()
        destino.mkdir(parents=True, exist_ok=True)
        dias = dias if dias is not None else config("BACKUP_RETENCAO_DIAS", default=30, cast=int)

        origem = Path(settings.DATABASES["default"]["NAME"])
        arquivo = destino / f"{PREFIXO}{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
        with closing(sqlite3.connect(origem)) as fonte, closing(sqlite3.connect(arquivo)) as copia:
            fonte.backup(copia)
            if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CommandError(f"O backup {arquivo.name} falhou na verificação de integridade.")
        self.stdout.write(self.style.SUCCESS(
            f"Backup criado: {arquivo} ({arquivo.stat().st_size / 1024:.0f} KB)"))

        limite = time.time() - dias * 86400
        for antigo in destino.glob(f"{PREFIXO}*.sqlite3"):
            if antigo != arquivo and antigo.stat().st_mtime < limite:
                antigo.unlink()
                self.stdout.write(f"Backup antigo removido: {antigo.name}")
