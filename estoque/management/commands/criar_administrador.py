"""
Cria o primeiro Administrador do sistema.

Uso interativo (pede a senha sem mostrar na tela):
    python manage.py criar_administrador --username admin --nome "Fulano"

Uso automatizado (ex.: deploy), com a senha em variável de ambiente:
    $env:REALBOX_ADMIN_PASSWORD = "..."   # PowerShell
    python manage.py criar_administrador --username admin --no-input
"""

import getpass
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from estoque.acesso import ADMINISTRADOR, definir_perfil, sincronizar_grupos

ENV_SENHA = "REALBOX_ADMIN_PASSWORD"


class Command(BaseCommand):
    help = "Cria um usuário Administrador (superusuário no grupo Administrador)."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--nome", default="", help="Nome completo (opcional).")
        parser.add_argument(
            "--se-nao-existir", action="store_true",
            help="Não faz nada (e não dá erro) se o usuário já existir. Usado na nuvem a cada publicação.",
        )
        parser.add_argument(
            "--no-input", action="store_true",
            help=f"Não perguntar a senha; usar a variável de ambiente {ENV_SENHA}.",
        )

    def _obter_senha(self, no_input, user):
        if no_input:
            senha = os.environ.get(ENV_SENHA)
            if not senha:
                raise CommandError(f"Defina a variável de ambiente {ENV_SENHA}.")
        else:
            senha = getpass.getpass("Senha: ")
            if senha != getpass.getpass("Repita a senha: "):
                raise CommandError("As senhas não conferem.")
        try:
            validate_password(senha, user)
        except ValidationError as exc:
            raise CommandError("Senha fraca: " + " ".join(exc.messages)) from exc
        return senha

    @transaction.atomic
    def handle(self, *args, username, nome, no_input, se_nao_existir=False, **options):
        User = get_user_model()
        if se_nao_existir and User.objects.filter(username__iexact=username).exists():
            self.stdout.write(f'Usuário "{username}" já existe: nada a fazer.')
            return
        if User.objects.filter(username__iexact=username).exists():
            raise CommandError(f'O usuário "{username}" já existe.')

        partes = nome.split(maxsplit=1)
        user = User(
            username=username,
            first_name=partes[0] if partes else "",
            last_name=partes[1] if len(partes) > 1 else "",
            is_superuser=True,
        )
        user.set_password(self._obter_senha(no_input, user))
        user.save()

        sincronizar_grupos()
        definir_perfil(user, ADMINISTRADOR)
        self.stdout.write(self.style.SUCCESS(f'Administrador "{username}" criado com sucesso.'))
