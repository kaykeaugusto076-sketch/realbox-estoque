"""
Usuários no Django Admin, de forma simples.

No lugar da lista técnica de permissões do Django, a tela de cada usuário
mostra as tarefas do sistema (as mesmas de acesso.TAREFAS) com uma chave
liga/desliga em cada uma. O Administrador clica no usuário, liga ou desliga
o que quiser e salva. O perfil continua sendo o ponto de partida.
"""

import json

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils.html import format_html

from . import acesso

User = get_user_model()

PERFIL_CHOICES = [(p, p) for p in reversed(acesso.PERFIS)]  # Funcionário, Gestor, Administrador


# --------------------------------------------------------------------------
# Widget: lista de tarefas com chave liga/desliga
# --------------------------------------------------------------------------
class TarefasWidget(forms.CheckboxSelectMultiple):
    template_name = "estoque/widgets/tarefas.html"

    class Media:
        css = {"all": ["css/admin_tarefas.css"]}
        js = ["js/admin_tarefas.js"]

    def get_context(self, name, value, attrs):
        ctx = super().get_context(name, value, attrs)
        marcadas = set(ctx["widget"]["value"] or [])
        base_id = ctx["widget"]["attrs"].get("id", f"id_{name}")
        ctx["tarefas"] = [
            {"t": t, "marcada": t.codigo in marcadas, "id": f"{base_id}_{i}"}
            for i, t in enumerate(acesso.TAREFAS)
        ]
        ctx["total"] = len(acesso.TAREFAS)
        ctx["presets_json"] = json.dumps(acesso.TAREFAS_POR_PERFIL)
        ctx["desabilitado"] = bool(ctx["widget"]["attrs"].get("disabled"))
        return ctx


def campo_tarefas(iniciais):
    return forms.MultipleChoiceField(
        label="Tarefas liberadas", required=False, initial=iniciais,
        choices=[(t.codigo, t.titulo) for t in acesso.TAREFAS],
        widget=TarefasWidget,
    )


# --------------------------------------------------------------------------
# Formulários
# --------------------------------------------------------------------------
class UsuarioAdminForm(forms.ModelForm):
    """Editar usuário: dados básicos, perfil e tarefas."""

    editor = None  # preenchido por UsuarioAdmin.get_form (quem está editando)

    perfil = forms.ChoiceField(
        label="Perfil", choices=PERFIL_CHOICES,
        help_text="Ao trocar o perfil, as tarefas padrão dele são marcadas abaixo.",
    )
    tarefas = campo_tarefas([])

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "is_active"]
        labels = {"username": "Usuário (login)", "first_name": "Nome",
                  "last_name": "Sobrenome", "is_active": "Ativo (pode fazer login)"}
        help_texts = {"username": "", "is_active": ""}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["perfil"].initial = acesso.perfil_do_usuario(self.instance) or acesso.FUNCIONARIO
        self.fields["tarefas"].initial = acesso.tarefas_do_usuario(self.instance)
        self.acesso_total = self.instance.is_superuser
        if self.acesso_total:
            self.fields["tarefas"].disabled = True
            self.fields["tarefas"].help_text = "Administrador principal: acesso a todas as tarefas, sempre."

    def clean(self):
        dados = super().clean()
        # Proteção: ninguém se tranca para fora do sistema.
        if self.editor and self.editor.pk == self.instance.pk:
            if dados.get("is_active") is False:
                self.add_error("is_active", "Você não pode desativar o seu próprio usuário.")
            if dados.get("perfil") and dados["perfil"] != acesso.ADMINISTRADOR:
                self.add_error("perfil", "Você não pode remover o seu próprio perfil de Administrador.")
            if not self.acesso_total and acesso.TAREFA_USUARIOS not in (dados.get("tarefas") or []):
                self.add_error("tarefas", 'Você não pode bloquear a sua própria tarefa '
                                          '"Gerenciar usuários e acessos".')
        return dados


class UsuarioAdminCriarForm(UserCreationForm):
    """Novo usuário: login, senha, nome, perfil e tarefas."""

    perfil = forms.ChoiceField(
        label="Perfil", choices=PERFIL_CHOICES,
        help_text="Ao trocar o perfil, as tarefas padrão dele são marcadas abaixo.",
    )
    tarefas = campo_tarefas([])

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name"]
        labels = {"username": "Usuário (login)", "first_name": "Nome", "last_name": "Sobrenome"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop("usable_password", None)  # a senha é sempre definida aqui
        self.fields["tarefas"].initial = acesso.TAREFAS_POR_PERFIL[acesso.FUNCIONARIO]

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Este nome de usuário já está em uso.")
        return username


# --------------------------------------------------------------------------
# Filtro da lista
# --------------------------------------------------------------------------
class PerfilFilter(admin.SimpleListFilter):
    title = "perfil"
    parameter_name = "perfil"

    def lookups(self, request, model_admin):
        return PERFIL_CHOICES

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(groups__name=self.value())
        return queryset


# --------------------------------------------------------------------------
# Admin de usuários
# --------------------------------------------------------------------------
class UsuarioAdmin(UserAdmin):
    form = UsuarioAdminForm
    add_form = UsuarioAdminCriarForm

    list_display = ["username", "nome", "perfil", "tarefas", "situacao"]
    list_display_links = ["username"]
    list_filter = [PerfilFilter, "is_active"]
    search_fields = ["username", "first_name", "last_name"]
    ordering = ["-is_active", "username"]
    list_per_page = 50
    filter_horizontal = []
    readonly_fields = ["senha"]

    # Acesso primeiro: é o motivo mais comum de abrir esta tela.
    fieldsets = [
        ("Acesso às tarefas", {
            "fields": ["perfil", "tarefas"],
            "description": "Clique em uma tarefa para liberar (verde) ou bloquear (cinza). "
                           "Depois clique em <strong>Salvar</strong>.",
        }),
        ("Dados da pessoa", {"fields": ["username", "first_name", "last_name", "is_active", "senha"]}),
    ]
    add_fieldsets = [
        ("Dados da pessoa", {"fields": ["username", "first_name", "last_name", "password1", "password2"]}),
        ("Acesso", {
            "fields": ["perfil", "tarefas"],
            "description": "Clique em uma tarefa para liberar (verde) ou bloquear (cinza).",
        }),
    ]

    # ----- colunas da lista -----
    @admin.display(description="nome", ordering="first_name")
    def nome(self, obj):
        return obj.get_full_name() or "—"

    @admin.display(description="perfil")
    def perfil(self, obj):
        return acesso.perfil_do_usuario(obj) or "Sem perfil"

    @admin.display(description="tarefas liberadas")
    def tarefas(self, obj):
        qtd = len(acesso.tarefas_do_usuario(obj))
        extra = " · personalizado" if acesso.tarefas_personalizadas(obj) else ""
        return f"{qtd} de {len(acesso.TAREFAS)}{extra}"

    @admin.display(description="situação", boolean=True, ordering="is_active")
    def situacao(self, obj):
        return obj.is_active

    @admin.display(description="senha")
    def senha(self, obj):
        if not obj.pk:
            return "—"
        url = reverse("admin:auth_user_password_change", args=[obj.pk])
        return format_html('<a class="button" href="{}">Trocar senha</a>', url)

    # ----- tela -----
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        # Um só botão: "Salvar" (volta para a lista).
        extra_context = {**(extra_context or {}),
                         "show_save_and_add_another": False, "show_save_and_continue": False}
        return super().changeform_view(request, object_id, form_url, extra_context)

    def response_add(self, request, obj, post_url_continue=None):
        # O UserAdmin padrão abre a edição após criar; aqui volta direto para a
        # lista (com a mensagem de sucesso), como nos demais cadastros.
        return admin.ModelAdmin.response_add(self, request, obj, post_url_continue)

    # ----- regras -----
    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("groups")

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)
        Form.editor = request.user
        return Form

    def has_change_permission(self, request, obj=None):
        # Só o administrador principal altera outro administrador principal.
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False  # usuários não são excluídos: desmarque "Ativo"

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        user = form.instance
        tarefas = None if user.is_superuser else form.cleaned_data["tarefas"]
        acesso.definir_perfil(user, form.cleaned_data["perfil"], tarefas)


admin.site.unregister(User)
admin.site.register(User, UsuarioAdmin)
# Grupos guardam só o nome do perfil; esconder deixa o Admin mais simples.
admin.site.unregister(Group)
