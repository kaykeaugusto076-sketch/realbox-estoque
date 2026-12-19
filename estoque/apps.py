from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sincronizar_grupos_apos_migrate(sender, using, **kwargs):
    # Import local: os models só podem ser importados com o app registry pronto.
    from .acesso import sincronizar_grupos

    sincronizar_grupos()


class EstoqueConfig(AppConfig):
    name = "estoque"
    verbose_name = "Estoque"

    def ready(self):
        # Após cada `migrate` (inclusive no banco de testes), garante que os
        # grupos Funcionário / Gestor / Administrador existam com as permissões certas.
        # As permissões dos models são criadas antes, pelo próprio Django,
        # porque o receiver dele (app auth) foi conectado primeiro.
        post_migrate.connect(
            _sincronizar_grupos_apos_migrate,
            sender=self,
            dispatch_uid="estoque.sincronizar_grupos",
        )
