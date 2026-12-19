"""
Controle de acesso da Real Box: perfis + tarefas liberadas por usuário.

TAREFAS
    São as ações do sistema que o Administrador libera ou bloqueia, uma a uma,
    na tela "Editar usuário" (uma chave liga/desliga para cada tarefa).
    Cada tarefa equivale a uma ou mais permissões do Django, gravadas no
    próprio usuário (user.user_permissions).

PERFIS (Funcionário, Gestor, Administrador)
    Indicam o cargo da pessoa e servem de ponto de partida: ao escolher um
    perfil, a tela marca as tarefas padrão dele. Depois o Administrador
    liga/desliga o que quiser. Os grupos do Django guardam só o nome do
    perfil, sem permissões; o que vale são as tarefas marcadas no usuário.

    Funcionário   -> consulta o estoque e registra movimentações.
                     No histórico vê apenas os próprios lançamentos.
    Gestor        -> + cadastros (produtos, categorias, setores) e histórico completo.
    Administrador -> + gestão de usuários e acessos.

As views checam *permissões* (ex.: "estoque.add_movimentacao"), nunca o nome
do perfil. O superusuário (administrador principal) tem acesso a tudo.
"""

from dataclasses import dataclass

from django.contrib.auth.models import Group, Permission
from django.db import transaction

FUNCIONARIO = "Funcionário"
GESTOR = "Gestor"
ADMINISTRADOR = "Administrador"

# Ordem do mais alto para o mais baixo (usada para descobrir o perfil principal).
PERFIS = [ADMINISTRADOR, GESTOR, FUNCIONARIO]


@dataclass(frozen=True)
class Tarefa:
    codigo: str
    titulo: str
    descricao: str
    icone: str  # classe do Bootstrap Icons
    permissoes: tuple


# Todas as tarefas do sistema, na ordem em que aparecem na tela.
TAREFAS = [
    Tarefa("estoque", "Ver o painel de estoque",
           "Consulta produtos, saldos e status (OK, Aviso, Urgente). É a tela inicial do sistema.",
           "bi-speedometer2",
           ("estoque.view_produto", "estoque.view_categoria", "estoque.view_setor")),
    Tarefa("movimentar", "Registrar entradas, saídas e devoluções",
           "Lança movimentações e vê o histórico dos próprios lançamentos.",
           "bi-arrow-left-right",
           ("estoque.add_movimentacao",)),
    Tarefa("historico", "Ver o histórico completo",
           "Vê as movimentações de todos os usuários e exporta para Excel/CSV.",
           "bi-clock-history",
           ("estoque.view_movimentacao",)),
    Tarefa("produtos", "Cadastrar e editar produtos",
           "Cria produtos, altera dados e limites, ativa e desativa.",
           "bi-box",
           ("estoque.add_produto", "estoque.change_produto")),
    Tarefa("categorias", "Cadastrar e editar categorias",
           "Cria, renomeia, ativa e desativa categorias.",
           "bi-tags",
           ("estoque.add_categoria", "estoque.change_categoria")),
    Tarefa("setores", "Cadastrar e editar setores",
           "Cria, renomeia, ativa e desativa setores.",
           "bi-diagram-3",
           ("estoque.add_setor", "estoque.change_setor")),
    Tarefa("usuarios", "Gerenciar usuários e acessos",
           "Cria usuários, troca senhas e libera ou bloqueia tarefas. Dá acesso ao Admin do Django.",
           "bi-people",
           ("auth.view_user", "auth.add_user", "auth.change_user", "auth.view_group")),
]
TAREFAS_POR_CODIGO = {t.codigo: t for t in TAREFAS}
TAREFA_USUARIOS = "usuarios"

# Tarefas que cada perfil recebe ao ser escolhido.
TAREFAS_POR_PERFIL = {
    FUNCIONARIO: ["estoque", "movimentar"],
    GESTOR: ["estoque", "movimentar", "historico", "produtos", "categorias", "setores"],
    ADMINISTRADOR: [t.codigo for t in TAREFAS],
}

# Permissões equivalentes de cada perfil (usado em testes e documentação).
PERMISSOES_POR_PERFIL = {
    perfil: [p for c in codigos for p in TAREFAS_POR_CODIGO[c].permissoes]
    for perfil, codigos in TAREFAS_POR_PERFIL.items()
}

# Atalhos usados pelas views.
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
    Cria os grupos de perfil que faltarem. Os grupos ficam sem permissões:
    o acesso de cada pessoa vem das tarefas marcadas no próprio usuário.
    É idempotente (roda após cada `migrate`).
    """
    resultado = {}
    for nome in PERFIS:
        grupo, criado = Group.objects.get_or_create(name=nome)
        grupo.permissions.clear()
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


def tarefas_do_usuario(user):
    """Códigos das tarefas liberadas para o usuário (todas, se for superusuário)."""
    if user.is_superuser:
        return [t.codigo for t in TAREFAS]
    if not user.pk:
        return []
    tem = {
        f"{app}.{codename}"
        for app, codename in user.user_permissions.values_list("content_type__app_label", "codename")
    }
    return [t.codigo for t in TAREFAS if set(t.permissoes) <= tem]


def tarefas_personalizadas(user, perfil=None):
    """True se as tarefas do usuário diferem das padrão do perfil dele."""
    perfil = perfil or perfil_do_usuario(user)
    if user.is_superuser or perfil is None:
        return False
    return set(tarefas_do_usuario(user)) != set(TAREFAS_POR_PERFIL[perfil])


@transaction.atomic
def definir_tarefas(user, codigos):
    """
    Deixa liberadas exatamente as tarefas informadas (as demais são bloqueadas).
    Quem gerencia usuários também ganha acesso ao Django Admin (is_staff).
    """
    invalidas = set(codigos) - set(TAREFAS_POR_CODIGO)
    if invalidas:
        raise ValueError(f"Tarefa inválida: {', '.join(sorted(invalidas))}")
    perms = [p for c in codigos for p in TAREFAS_POR_CODIGO[c].permissoes]
    user.user_permissions.set(_buscar_permissoes(perms))
    user.is_staff = user.is_superuser or TAREFA_USUARIOS in codigos
    user.save(update_fields=["is_staff"])
    # Limpa o cache de permissões do objeto (vale para o resto desta requisição).
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        user.__dict__.pop(attr, None)


@transaction.atomic
def definir_perfil(user, perfil, tarefas=None):
    """
    Coloca o usuário em exatamente um perfil e define as tarefas dele.
    Sem `tarefas`, usa as tarefas padrão do perfil.
    """
    if perfil not in TAREFAS_POR_PERFIL:
        raise ValueError(f"Perfil inválido: {perfil}")
    user.groups.remove(*Group.objects.filter(name__in=PERFIS))
    user.groups.add(Group.objects.get(name=perfil))
    if perfil != ADMINISTRADOR and user.is_superuser:
        user.is_superuser = False  # o perfil escolhido é o que vale
        user.save(update_fields=["is_superuser"])
    definir_tarefas(user, TAREFAS_POR_PERFIL[perfil] if tarefas is None else tarefas)
