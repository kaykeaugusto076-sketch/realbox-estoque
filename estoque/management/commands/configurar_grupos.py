from django.core.management.base import BaseCommand

from estoque.acesso import sincronizar_grupos


class Command(BaseCommand):
    help = "Cria os grupos de perfil (Funcionário, Gestor, Administrador)."

    def handle(self, *args, **options):
        for nome, criado in sincronizar_grupos().items():
            acao = "criado" if criado else "já existia"
            self.stdout.write(self.style.SUCCESS(f"Perfil {nome}: {acao}"))
        self.stdout.write("As tarefas de cada pessoa são definidas em Usuários > Editar.")
