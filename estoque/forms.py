"""Formulários do sistema (todos já com classes do Bootstrap 5)."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm

from .acesso import (
    ADMINISTRADOR, PERFIS, TAREFA_USUARIOS, TAREFAS, TAREFAS_POR_PERFIL, perfil_do_usuario,
    tarefas_do_usuario,
)
from .models import Categoria, Movimentacao, Produto, Setor, StatusEstoque

User = get_user_model()


# --------------------------------------------------------------------------
# Utilitários
# --------------------------------------------------------------------------
class BootstrapMixin:
    """Aplica as classes do Bootstrap aos widgets automaticamente."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                css = "form-check-input"
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            w.attrs["class"] = f"{w.attrs.get('class', '')} {css}".strip()

    def full_clean(self):
        super().full_clean()
        # Campos com erro ganham a borda vermelha do Bootstrap.
        for nome in self.errors:
            if nome in self.fields:
                w = self.fields[nome].widget
                w.attrs["class"] = f"{w.attrs.get('class', '')} is-invalid".strip()


def campo_quantidade(label, **kwargs):
    """
    Campo decimal que aceita vírgula ou ponto ("2,5" ou "2.5"),
    exibido como texto com teclado numérico no celular.
    """
    return forms.DecimalField(
        label=label, max_digits=12, decimal_places=3, localize=True,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        **kwargs,
    )


def _ativos_mais_atual(model, instancia_atual=None):
    """Itens ativos + o item atual (mesmo inativo), para não quebrar a edição."""
    qs = model.objects.filter(ativo=True)
    if instancia_atual is not None:
        qs = model.objects.filter(pk=instancia_atual.pk) | qs
    return qs.order_by("nome").distinct()


# --------------------------------------------------------------------------
# Login
# --------------------------------------------------------------------------
class LoginForm(AuthenticationForm):
    """Formulário de login com classes do Bootstrap e mensagens em português."""

    error_messages = {
        "invalid_login": "Usuário ou senha incorretos.",
        "inactive": "Este usuário está desativado. Procure o administrador.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Usuário"
        self.fields["username"].widget.attrs.update(
            {"class": "form-control", "placeholder": "seu.usuario", "autofocus": True}
        )
        self.fields["password"].widget.attrs.update(
            {"class": "form-control", "placeholder": "••••••••"}
        )


# --------------------------------------------------------------------------
# Movimentação
# --------------------------------------------------------------------------
class MovimentacaoForm(BootstrapMixin, forms.Form):
    """
    Formulário da tela /movimentar/. Ele só valida a digitação; a gravação
    (com trava e checagem de saldo) é feita por services.registrar_movimentacao.
    """

    tipo = forms.ChoiceField(label="Tipo", choices=Movimentacao.Tipo.choices,
                             widget=forms.RadioSelect)
    produto = forms.ModelChoiceField(
        label="Produto",
        queryset=Produto.objects.filter(ativo=True).order_by("codigo"),
        empty_label="Selecione o produto…",
    )
    quantidade = campo_quantidade("Quantidade")
    setor = forms.ModelChoiceField(
        label="Setor", required=False,
        queryset=Setor.objects.filter(ativo=True).order_by("nome"),
        empty_label="Selecione o setor…",
    )
    pessoa_retirou = forms.CharField(label="Pessoa que retirou", max_length=120, required=False)
    motivo = forms.CharField(label="Motivo", max_length=200, required=False,
                             widget=forms.TextInput(attrs={"placeholder": "Ex.: sobra da produção, item com defeito…"}))
    observacao = forms.CharField(label="Observação", required=False,
                                 widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # RadioSelect não é Select: troca a classe aplicada pelo mixin.
        self.fields["tipo"].widget.attrs["class"] = "btn-check"
        self.fields["produto"].label_from_instance = (
            lambda p: f"{p.codigo} — {p.descricao} ({p.localizacao or 's/ local'})"
        )

    def clean_quantidade(self):
        qtd = self.cleaned_data["quantidade"]
        if qtd is not None and qtd <= 0:
            raise forms.ValidationError("A quantidade deve ser maior que zero.")
        return qtd

    def clean(self):
        dados = super().clean()
        tipo = dados.get("tipo")
        # A tela só mostra os campos de cada tipo; aqui descartamos o que não se aplica:
        #   entrada  -> sem setor, pessoa ou motivo (é reposição de estoque)
        #   saída    -> setor e pessoa obrigatórios, sem motivo
        #   devolução-> setor opcional e motivo obrigatório, sem pessoa
        if tipo == Movimentacao.Tipo.ENTRADA:
            dados["setor"] = None
        if tipo != Movimentacao.Tipo.SAIDA:
            dados["pessoa_retirou"] = ""
        if tipo != Movimentacao.Tipo.DEVOLUCAO:
            dados["motivo"] = ""
        elif not (dados.get("motivo") or "").strip():
            self.add_error("motivo", "Na devolução, informe o motivo.")
        if tipo == Movimentacao.Tipo.SAIDA:
            if not dados.get("setor"):
                self.add_error("setor", "Na saída, informe o setor que está retirando.")
            if not (dados.get("pessoa_retirou") or "").strip():
                self.add_error("pessoa_retirou", "Na saída, informe quem retirou o material.")
        return dados


# --------------------------------------------------------------------------
# Cadastros
# --------------------------------------------------------------------------
class NomeUnicoMixin:
    """Impede nomes repetidos ignorando maiúsculas/minúsculas e espaços."""

    def clean_nome(self):
        nome = " ".join(self.cleaned_data["nome"].split())
        model = self._meta.model
        duplicado = model.objects.filter(nome__iexact=nome).exclude(pk=self.instance.pk)
        if duplicado.exists():
            raise forms.ValidationError(f"Já existe um(a) {model._meta.verbose_name} com este nome.")
        return nome


class CategoriaForm(NomeUnicoMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ["nome"]


class SetorForm(NomeUnicoMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Setor
        fields = ["nome"]


class ProdutoForm(BootstrapMixin, forms.ModelForm):
    estoque_minimo = campo_quantidade("Estoque mínimo", min_value=0,
                                      help_text="Saldo igual ou abaixo = URGENTE.")
    estoque_alerta = campo_quantidade("Estoque de alerta", min_value=0,
                                      help_text="Saldo igual ou abaixo = AVISO (≥ mínimo).")
    # Só aparece no cadastro de um produto novo. Vira uma ENTRADA no histórico.
    saldo_inicial = campo_quantidade("Saldo inicial", required=False, min_value=0,
                                     help_text="Opcional. Gera uma entrada no histórico.")

    class Meta:
        model = Produto
        fields = ["codigo", "descricao", "categoria", "localizacao", "unidade_medida",
                  "estoque_minimo", "estoque_alerta"]
        widgets = {
            "codigo": forms.TextInput(attrs={"style": "text-transform:uppercase"}),
            "localizacao": forms.TextInput(attrs={"placeholder": "Ex.: 1A003",
                                                  "style": "text-transform:uppercase"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        atual = self.instance.categoria if self.instance.pk else None
        self.fields["categoria"].queryset = _ativos_mais_atual(Categoria, atual)
        self.fields["categoria"].empty_label = "Selecione a categoria…"
        if self.instance.pk:
            del self.fields["saldo_inicial"]

    def clean_codigo(self):
        codigo = self.cleaned_data["codigo"].strip().upper()
        if Produto.objects.filter(codigo__iexact=codigo).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Já existe um produto com este código.")
        return codigo

    def clean_localizacao(self):
        return (self.cleaned_data.get("localizacao") or "").strip().upper()

    def clean(self):
        dados = super().clean()
        minimo, alerta = dados.get("estoque_minimo"), dados.get("estoque_alerta")
        if minimo is not None and alerta is not None and alerta < minimo:
            self.add_error("estoque_alerta", "O estoque de alerta deve ser maior ou igual ao mínimo.")
        return dados


# --------------------------------------------------------------------------
# Usuários (somente Administrador)
# --------------------------------------------------------------------------
PERFIL_CHOICES = [(p, p) for p in reversed(PERFIS)]  # Funcionário, Gestor, Administrador


class TarefasMixin:
    """
    Campo "tarefas": uma chave liga/desliga para cada tarefa do sistema.
    O template desenha cada opção (ver usuario_form.html); aqui só validamos.
    """

    def _criar_campo_tarefas(self, iniciais):
        self.fields["tarefas"] = forms.MultipleChoiceField(
            label="Tarefas liberadas", required=False,
            choices=[(t.codigo, t.titulo) for t in TAREFAS],
            widget=forms.CheckboxSelectMultiple, initial=iniciais,
        )

    def tarefas_para_tela(self):
        """Lista (tarefa, marcada?) para o template montar as chaves."""
        campo = self["tarefas"]
        marcadas = set(campo.value() or [])
        return [(t, t.codigo in marcadas) for t in TAREFAS]


class UsuarioCriarForm(TarefasMixin, BootstrapMixin, UserCreationForm):
    perfil = forms.ChoiceField(label="Perfil de acesso", choices=PERFIL_CHOICES)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name"]  # sem e-mail: o sistema não usa
        labels = {"username": "Usuário (login)", "first_name": "Nome", "last_name": "Sobrenome"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # O UserCreationForm do Django tem a opção "senha utilizável"; aqui é sempre sim.
        self.fields.pop("usable_password", None)
        self._criar_campo_tarefas(TAREFAS_POR_PERFIL[PERFIL_CHOICES[0][0]])

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Este nome de usuário já está em uso.")
        return username


class UsuarioEditarForm(TarefasMixin, BootstrapMixin, forms.ModelForm):
    perfil = forms.ChoiceField(label="Perfil de acesso", choices=PERFIL_CHOICES)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "is_active"]
        labels = {"first_name": "Nome", "last_name": "Sobrenome",
                  "is_active": "Ativo (pode fazer login)"}

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        self.fields["perfil"].initial = perfil_do_usuario(self.instance)
        self._criar_campo_tarefas(tarefas_do_usuario(self.instance))
        # O administrador principal (superusuário) sempre tem acesso total.
        self.acesso_total = self.instance.is_superuser
        if self.acesso_total:
            self.fields["tarefas"].disabled = True

    def clean(self):
        dados = super().clean()
        # Proteção: o administrador não pode se trancar para fora do sistema.
        if self.editor and self.editor.pk == self.instance.pk:
            if dados.get("is_active") is False:
                self.add_error("is_active", "Você não pode desativar o seu próprio usuário.")
            if dados.get("perfil") and dados["perfil"] != ADMINISTRADOR:
                self.add_error("perfil", "Você não pode remover o seu próprio perfil de Administrador.")
            if TAREFA_USUARIOS not in (dados.get("tarefas") or []) and not self.acesso_total:
                self.add_error("tarefas", "Você não pode bloquear a sua própria tarefa "
                                          "\"Gerenciar usuários e acessos\".")
        return dados


class UsuarioSenhaForm(BootstrapMixin, SetPasswordForm):
    """Administrador define uma nova senha para o usuário (ex.: esqueceu a senha)."""


# --------------------------------------------------------------------------
# Filtros (formulários GET)
# --------------------------------------------------------------------------
class PainelFiltroForm(BootstrapMixin, forms.Form):
    q = forms.CharField(label="Buscar", required=False,
                        widget=forms.TextInput(attrs={"placeholder": "Código, descrição ou local"}))
    categoria = forms.ModelChoiceField(label="Categoria", required=False,
                                       queryset=Categoria.objects.filter(ativo=True),
                                       empty_label="Todas")
    status = forms.ChoiceField(label="Status", required=False,
                               choices=[("", "Todos")] + StatusEstoque.choices)


class HistoricoFiltroForm(BootstrapMixin, forms.Form):
    data_inicio = forms.DateField(label="De", required=False,
                                  widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    data_fim = forms.DateField(label="Até", required=False,
                               widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    produto = forms.CharField(label="Produto", required=False,
                              widget=forms.TextInput(attrs={"placeholder": "Código ou descrição"}))
    setor = forms.ModelChoiceField(label="Setor", required=False,
                                   queryset=Setor.objects.order_by("nome"), empty_label="Todos")
    tipo = forms.ChoiceField(label="Tipo", required=False,
                             choices=[("", "Todos")] + Movimentacao.Tipo.choices)

    def clean(self):
        dados = super().clean()
        ini, fim = dados.get("data_inicio"), dados.get("data_fim")
        if ini and fim and ini > fim:
            self.add_error("data_fim", "A data final deve ser depois da inicial.")
        return dados


class UsuarioFiltroForm(BootstrapMixin, forms.Form):
    q = forms.CharField(label="Buscar", required=False,
                        widget=forms.TextInput(attrs={"placeholder": "Usuário ou nome"}))
