from django.core.management.base import BaseCommand

from estoque.acesso import PERMISSOES_POR_PERFIL, sincronizar_grupos


class Command(BaseCommand):
    help = "Cria/sincroniza os grupos Funcionário, Gestor e Administrador com suas permissões."

    def handle(self, *args, **options):
        for nome, criado in sincronizar_grupos().items():
            total = len(PERMISSOES_POR_PERFIL[nome])
            acao = "criado" if criado else "atualizado"
            self.stdout.write(self.style.SUCCESS(f"Grupo {nome}: {acao} ({total} permissões)"))
