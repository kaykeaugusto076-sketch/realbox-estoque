"""
Perfis de acesso (RBAC) da Real Box, baseados em Grupos do Django.

    Funcionário   -> consulta o estoque e registra movimentações.
                     No histórico vê apenas os próprios lançamentos.
    Gestor        -> tudo do Funcionário + cadastros (produtos, categorias,
                     setores) + histórico completo.
    Administrador -> tudo do Gestor + gestão de usuários (cria acessos e
                     define o perfil de cada um).

As views checam *permissões* (ex.: "estoque.add_movimentacao"), nunca o nome
do grupo. Assim, o Administrador pode, se precisar, liberar uma permissão
avulsa para um usuário específico sem mudar o perfil dele.

Os grupos são recriados/sincronizados automaticamente após cada `migrate`
(ver apps.py). Para forçar: `python manage.py configurar_grupos`.
"""

from django.contrib.auth.models import Group, Permission
from django.db import transaction

FUNCIONARIO = "Funcionário"
GESTOR = "Gestor"
ADMINISTRADOR = "Administrador"

# Ordem do mais alto para o mais baixo (usada para descobrir o perfil principal).
PERFIS = [ADMINISTRADOR, GESTOR, FUNCIONARIO]

_PERMS_FUNCIONARIO = [
    "estoque.view_produto",
    "estoque.view_categoria",
    "estoque.view_setor",
    "estoque.add_movimentacao",
]

_PERMS_GESTOR = _PERMS_FUNCIONARIO + [
    "estoque.add_produto", "estoque.change_produto",
    "estoque.add_categoria", "estoque.change_categoria",
    "estoque.add_setor", "estoque.change_setor",
    "estoque.view_movimentacao",  # = histórico completo
]

_PERMS_ADMINISTRADOR = _PERMS_GESTOR + [
    "auth.view_user", "auth.add_user", "auth.change_user",
    "auth.view_group",
]

PERMISSOES_POR_PERFIL = {
    FUNCIONARIO: _PERMS_FUNCIONARIO,
    GESTOR: _PERMS_GESTOR,
    ADMINISTRADOR: _PERMS_ADMINISTRADOR,
}

# Atalhos usados pelas views (Etapa 4).
PERM_MOVIMENTAR = "estoque.add_movimentacao"
PERM_HISTORICO_COMPLETO = "estoque.view_movimentacao"
PERM_GERENCIAR_USUARIOS = "auth.change_user"


def _buscar_permissoes(codigos):
    """Converte "app.codename" em objetos Permission, falhando se algum não existir."""
    perms = []
    for codigo in codigos:
        app_label, codename = codigo.split(".", 1)
        try:
            perms.append(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )
        except Permission.DoesNotExist as exc:
            raise RuntimeError(f"Permissão inexistente: {codigo}") from exc
    return perms


@transaction.atomic
def sincronizar_grupos():
    """
    Cria os grupos que faltarem e deixa as permissões de cada um exatamente
    como definido em PERMISSOES_POR_PERFIL. É idempotente.
    """
    resultado = {}
    for nome, codigos in PERMISSOES_POR_PERFIL.items():
        grupo, criado = Group.objects.get_or_create(name=nome)
        grupo.permissions.set(_buscar_permissoes(codigos))
        resultado[nome] = criado
    return resultado


def perfil_do_usuario(user):
    """Nome do perfil principal do usuário, ou None se não tiver nenhum."""
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return ADMINISTRADOR
    nomes = set(user.groups.values_list("name", flat=True))
    return next((p for p in PERFIS if p in nomes), None)


@transaction.atomic
def definir_perfil(user, perfil):
    """
    Coloca o usuário em exatamente um perfil (remove os demais).
    Administradores também ganham acesso ao Django Admin (is_staff).
    """
    if perfil not in PERMISSOES_POR_PERFIL:
        raise ValueError(f"Perfil inválido: {perfil}")
    user.groups.remove(*Group.objects.filter(name__in=PERFIS))
    user.groups.add(Group.objects.get(name=perfil))
    user.is_staff = perfil == ADMINISTRADOR
    if perfil != ADMINISTRADOR:
        user.is_superuser = False  # o perfil escolhido é o que vale
    user.save(update_fields=["is_staff", "is_superuser"])
