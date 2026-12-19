"""
Django Admin do estoque.

O admin é uma ferramenta de apoio para o Administrador. O uso diário acontece
nas telas do sistema (Etapa 5). Por isso:
- Nada é excluído: há ações "Ativar" / "Inativar" no lugar de "Excluir".
- O saldo do produto é somente leitura: ele só muda por movimentação.
- Movimentações são somente leitura aqui. Lançamentos são feitos pela tela
  /movimentar/, que atualiza o saldo dentro de uma transação segura.
"""

from django.contrib import admin, messages
from django.utils.html import format_html

from .models import STATUS_COR, Categoria, Movimentacao, Produto, Setor


# --------------------------------------------------------------------------
# Ações e base comum para cadastros com soft delete
# --------------------------------------------------------------------------
@admin.action(description="Ativar selecionados")
def ativar_selecionados(modeladmin, request, queryset):
    total = queryset.update(ativo=True)
    modeladmin.message_user(request, f"{total} registro(s) ativado(s).", messages.SUCCESS)


@admin.action(description="Inativar selecionados")
def inativar_selecionados(modeladmin, request, queryset):
    total = queryset.update(ativo=False)
    modeladmin.message_user(request, f"{total} registro(s) inativado(s).", messages.WARNING)


class CadastroAdmin(admin.ModelAdmin):
    actions = [ativar_selecionados, inativar_selecionados]
    list_filter = ["ativo"]
    readonly_fields = ["criado_em", "atualizado_em"]
    list_per_page = 50

    def has_delete_permission(self, request, obj=None):
        return False  # soft delete apenas

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


@admin.register(Setor)
class SetorAdmin(CadastroAdmin):
    list_display = ["nome", "ativo", "atualizado_em"]
    search_fields = ["nome"]


@admin.register(Categoria)
class CategoriaAdmin(CadastroAdmin):
    list_display = ["nome", "ativo", "atualizado_em"]
    search_fields = ["nome"]


# --------------------------------------------------------------------------
# Produto
# --------------------------------------------------------------------------
class MovimentacaoInline(admin.TabularInline):
    """Últimas movimentações do produto, apenas para consulta."""

    model = Movimentacao
    fields = ["data_hora", "tipo", "quantidade", "saldo_apos", "setor", "pessoa_retirou", "motivo", "usuario_operador"]
    readonly_fields = fields
    extra = 0
    max_num = 0
    can_delete = False
    show_change_link = False
    ordering = ["-data_hora"]
    verbose_name_plural = "movimentações recentes"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("setor", "usuario_operador")


@admin.register(Produto)
class ProdutoAdmin(CadastroAdmin):
    list_display = [
        "codigo", "descricao", "categoria", "localizacao", "unidade_medida",
        "saldo_atual", "estoque_minimo", "estoque_alerta", "status_badge", "ativo",
    ]
    list_display_links = ["codigo", "descricao"]
    list_filter = ["ativo", "categoria", "unidade_medida"]
    search_fields = ["codigo", "descricao", "localizacao"]
    list_select_related = ["categoria"]
    autocomplete_fields = ["categoria"]
    readonly_fields = ["saldo_atual", "criado_em", "atualizado_em"]
    inlines = [MovimentacaoInline]
    fieldsets = [
        ("Identificação", {"fields": ["codigo", "descricao", "categoria", "localizacao", "unidade_medida"]}),
        ("Estoque", {
            "fields": ["saldo_atual", "estoque_minimo", "estoque_alerta"],
            "description": "O saldo é atualizado automaticamente pelas movimentações.",
        }),
        ("Situação", {"fields": ["ativo", "criado_em", "atualizado_em"]}),
    ]

    @admin.display(description="status")
    def status_badge(self, obj):
        # Cores equivalentes às classes do Bootstrap usadas nos templates.
        cores = {"success": "#198754", "warning": "#fd7e14", "danger": "#dc3545"}
        status = obj.status_estoque
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;border-radius:10px;'
            'font-weight:600;font-size:11px">{}</span>',
            cores[STATUS_COR[status]], status.label,
        )


# --------------------------------------------------------------------------
# Movimentação (somente leitura)
# --------------------------------------------------------------------------
@admin.register(Movimentacao)
class MovimentacaoAdmin(admin.ModelAdmin):
    list_display = [
        "data_hora", "tipo", "produto", "quantidade", "saldo_apos",
        "setor", "pessoa_retirou", "motivo", "usuario_operador",
    ]
    list_filter = ["tipo", "setor", ("data_hora", admin.DateFieldListFilter)]
    search_fields = ["produto__codigo", "produto__descricao", "pessoa_retirou", "motivo", "observacao"]
    list_select_related = ["produto", "setor", "usuario_operador"]
    date_hierarchy = "data_hora"
    list_per_page = 50

    def has_add_permission(self, request):
        return False  # lançamentos só pela tela /movimentar/

    def has_change_permission(self, request, obj=None):
        return False  # histórico é imutável

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "Real Box - Controle de Insumos"
admin.site.site_title = "Real Box Admin"
admin.site.index_title = "Administração"

# Usuários (tela simples com as tarefas liga/desliga)
from . import admin_usuarios  # noqa: E402,F401  (registra o UsuarioAdmin)
