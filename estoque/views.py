"""
Views do sistema.

Segurança em duas camadas:
- Login: exigido em todas as views pelo LoginRequiredMiddleware (settings.py).
- Permissão: cada view declara `permission_required`; sem permissão -> 403.
"""

import csv
import json

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, FormView, ListView, UpdateView

from . import acesso
from .formatacao import formatar_qtd
from .forms import (
    CategoriaForm, HistoricoFiltroForm, MovimentacaoForm, PainelFiltroForm, ProdutoForm,
    SetorForm, UsuarioCriarForm, UsuarioEditarForm, UsuarioFiltroForm, UsuarioSenhaForm,
)
from .models import Categoria, Movimentacao, Produto, Setor, StatusEstoque
from .services import registrar_movimentacao

User = get_user_model()
ITENS_POR_PAGINA = 50


# --------------------------------------------------------------------------
# Utilitários
# --------------------------------------------------------------------------
class Permissao(PermissionRequiredMixin):
    """Sem permissão -> página 403 (em vez de mandar de volta ao login)."""

    raise_exception = True


def _url_segura(request, url, padrao):
    """Só aceita `next` que aponte para o próprio sistema (evita open redirect)."""
    if url and url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return url
    return padrao


def _copiar_erros(erro: ValidationError, form):
    """Leva os erros do serviço para os campos do formulário."""
    if hasattr(erro, "error_dict"):
        for campo, msgs in erro.message_dict.items():
            form.add_error(campo if campo in form.fields else None, msgs)
    else:
        form.add_error(None, erro.messages)


# --------------------------------------------------------------------------
# Painel
# --------------------------------------------------------------------------
class PainelView(ListView):
    """Cards de resumo + tabela de estoque com busca e filtros."""

    template_name = "estoque/painel.html"
    context_object_name = "produtos"
    paginate_by = ITENS_POR_PAGINA

    def dispatch(self, request, *args, **kwargs):
        # Sem a tarefa "Ver o painel": leva para a primeira tela liberada;
        # se não tiver nenhuma, mostra orientação em vez de um erro seco.
        u = request.user
        if not u.has_perm("estoque.view_produto"):
            alternativas = [
                (acesso.PERM_MOVIMENTAR, "movimentar"),
                (acesso.PERM_HISTORICO_COMPLETO, "historico"),
                ("estoque.change_produto", "produto_lista"),
                ("estoque.change_categoria", "categoria_lista"),
                ("estoque.change_setor", "setor_lista"),
                ("auth.view_user", "usuario_lista"),
            ]
            for perm, url in alternativas:
                if u.has_perm(perm):
                    return redirect(url)
            return render(request, "estoque/sem_perfil.html", status=403)
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        self.base = Produto.objects.filter(ativo=True).com_status()
        qs = self.base.select_related("categoria")
        self.filtro = PainelFiltroForm(self.request.GET or None)
        if self.filtro.is_valid():
            f = self.filtro.cleaned_data
            if f["q"]:
                termo = f["q"].strip()
                qs = qs.filter(Q(codigo__icontains=termo) | Q(descricao__icontains=termo)
                               | Q(localizacao__icontains=termo))
            if f["categoria"]:
                qs = qs.filter(categoria=f["categoria"])
            if f["status"]:
                qs = qs.filter(status=f["status"])
        return qs.order_by("codigo")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Totais sempre sobre todo o estoque ativo (independem do filtro).
        ctx["cards"] = self.base.aggregate(
            total=Count("id"),
            ok=Count("id", filter=Q(status=StatusEstoque.OK)),
            aviso=Count("id", filter=Q(status=StatusEstoque.AVISO)),
            urgente=Count("id", filter=Q(status=StatusEstoque.URGENTE)),
        )
        ctx["filtro"] = self.filtro
        ctx["StatusEstoque"] = StatusEstoque
        return ctx


# --------------------------------------------------------------------------
# Movimentação
# --------------------------------------------------------------------------
class MovimentarView(Permissao, FormView):
    """Registra entrada, saída ou devolução (atalho a partir da tabela do painel)."""

    permission_required = acesso.PERM_MOVIMENTAR
    form_class = MovimentacaoForm
    template_name = "estoque/movimentar.html"

    def get_initial(self):
        inicial = {"tipo": self.request.GET.get("tipo") or Movimentacao.Tipo.SAIDA}
        if self.request.GET.get("produto", "").isdigit():
            inicial["produto"] = self.request.GET["produto"]
        return inicial

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Saldo de cada produto para a tela mostrar o disponível ao selecionar.
        ctx["produtos_info"] = {
            p.pk: {"saldo": formatar_qtd(p.saldo_atual), "un": p.unidade_medida,
                   "status": p.status_estoque.label, "cor": p.status_cor}
            for p in Produto.objects.filter(ativo=True)
        }
        ctx["ultimas"] = (Movimentacao.objects.filter(usuario_operador=self.request.user)
                          .select_related("produto", "setor")[:5])
        # Só repassa `next` se for um endereço do próprio sistema (usado no botão "Voltar").
        ctx["next"] = _url_segura(self.request, self.request.GET.get("next") or self.request.POST.get("next"), "")
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            mov = registrar_movimentacao(
                produto=d["produto"], tipo=d["tipo"], quantidade=d["quantidade"],
                usuario=self.request.user, setor=d.get("setor"),
                pessoa_retirou=d.get("pessoa_retirou", ""), motivo=d.get("motivo", ""),
                observacao=d.get("observacao", ""),
            )
        except ValidationError as erro:
            _copiar_erros(erro, form)
            return self.form_invalid(form)

        p = mov.produto
        messages.success(
            self.request,
            f"{mov.get_tipo_display()} de {formatar_qtd(mov.quantidade)} {p.unidade_medida} "
            f"registrada para {p.codigo}. Saldo atual: {formatar_qtd(p.saldo_atual)} {p.unidade_medida}.",
        )
        if p.status_estoque != StatusEstoque.OK:
            messages.warning(self.request,
                             f"Atenção: {p.codigo} está com estoque em {p.status_estoque.label.upper()}.")
        padrao = f"{reverse('movimentar')}?tipo={mov.tipo}"
        return HttpResponseRedirect(_url_segura(self.request, self.request.POST.get("next"), padrao))


# --------------------------------------------------------------------------
# Histórico
# --------------------------------------------------------------------------
class HistoricoView(Permissao, ListView):
    """
    Gestor/Administrador: histórico completo.
    Funcionário: apenas as movimentações que ele mesmo registrou.
    ?exportar=csv baixa o resultado filtrado (abre direto no Excel).
    """

    template_name = "estoque/historico.html"
    context_object_name = "movimentacoes"
    paginate_by = ITENS_POR_PAGINA

    def has_permission(self):
        u = self.request.user
        return u.has_perm(acesso.PERM_HISTORICO_COMPLETO) or u.has_perm(acesso.PERM_MOVIMENTAR)

    @property
    def completo(self):
        return self.request.user.has_perm(acesso.PERM_HISTORICO_COMPLETO)

    def get_queryset(self):
        qs = Movimentacao.objects.select_related("produto", "setor", "usuario_operador")
        if not self.completo:
            qs = qs.filter(usuario_operador=self.request.user)
        self.filtro = HistoricoFiltroForm(self.request.GET or None)
        if self.filtro.is_valid():
            f = self.filtro.cleaned_data
            if f["data_inicio"]:
                qs = qs.filter(data_hora__date__gte=f["data_inicio"])
            if f["data_fim"]:
                qs = qs.filter(data_hora__date__lte=f["data_fim"])
            if f["produto"]:
                termo = f["produto"].strip()
                qs = qs.filter(Q(produto__codigo__icontains=termo) | Q(produto__descricao__icontains=termo))
            if f["setor"]:
                qs = qs.filter(setor=f["setor"])
            if f["tipo"]:
                qs = qs.filter(tipo=f["tipo"])
        elif self.filtro.is_bound:
            qs = qs.none()  # filtro inválido (ex.: datas invertidas): não lista nada
        return qs

    def get(self, request, *args, **kwargs):
        if request.GET.get("exportar") == "csv":
            return self._exportar_csv(self.get_queryset())
        return super().get(request, *args, **kwargs)

    def _exportar_csv(self, qs):
        agora = timezone.localtime().strftime("%Y%m%d-%H%M")
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="historico-{agora}.csv"'
        resp.write("﻿")  # BOM: o Excel reconhece os acentos
        w = csv.writer(resp, delimiter=";")
        w.writerow(["Data/hora", "Tipo", "Código", "Descrição", "Quantidade", "Unidade",
                    "Saldo após", "Setor", "Pessoa que retirou", "Motivo", "Operador", "Observação"])
        for m in qs.iterator(chunk_size=2000):
            w.writerow([
                timezone.localtime(m.data_hora).strftime("%d/%m/%Y %H:%M"), m.get_tipo_display(),
                m.produto.codigo, m.produto.descricao, formatar_qtd(m.quantidade),
                m.produto.unidade_medida, formatar_qtd(m.saldo_apos), m.setor or "",
                m.pessoa_retirou, m.motivo, m.usuario_operador.get_username(), m.observacao,
            ])
        return resp

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["filtro"] = self.filtro
        ctx["completo"] = self.completo
        return ctx


# --------------------------------------------------------------------------
# Cadastros: ativar / inativar (soft delete)
# --------------------------------------------------------------------------
class AlternarAtivoView(Permissao, View):
    """POST: ativa ou inativa um registro. Nunca exclui."""

    http_method_names = ["post"]
    model = None
    url_lista = None

    def get_permission_required(self):
        return [f"estoque.change_{self.model._meta.model_name}"]

    def post(self, request, pk):
        obj = get_object_or_404(self.model, pk=pk)
        if obj.ativo:
            obj.inativar()
            messages.warning(request, f'"{obj}" foi inativado(a).')
        else:
            obj.ativar()
            messages.success(request, f'"{obj}" foi reativado(a).')
        return redirect(_url_segura(request, request.POST.get("next"), reverse(self.url_lista)))


class FiltroAtivoMixin:
    """Filtro ?situacao=ativos|inativos|todos usado nas listas de cadastro."""

    def filtrar_situacao(self, qs):
        self.situacao = self.request.GET.get("situacao", "ativos")
        if self.situacao == "ativos":
            return qs.filter(ativo=True)
        if self.situacao == "inativos":
            return qs.filter(ativo=False)
        self.situacao = "todos"
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["situacao"] = self.situacao
        ctx["busca"] = self.request.GET.get("q", "")
        return ctx


# --------------------------------------------------------------------------
# Produtos
# --------------------------------------------------------------------------
class ProdutoListView(Permissao, FiltroAtivoMixin, ListView):
    permission_required = "estoque.change_produto"
    template_name = "estoque/produto_lista.html"
    context_object_name = "produtos"
    paginate_by = ITENS_POR_PAGINA

    def get_queryset(self):
        qs = self.filtrar_situacao(Produto.objects.select_related("categoria"))
        termo = self.request.GET.get("q", "").strip()
        if termo:
            qs = qs.filter(Q(codigo__icontains=termo) | Q(descricao__icontains=termo)
                           | Q(localizacao__icontains=termo))
        return qs.order_by("codigo")


class ProdutoCreateView(Permissao, CreateView):
    permission_required = "estoque.add_produto"
    model = Produto
    form_class = ProdutoForm
    template_name = "estoque/produto_form.html"
    success_url = reverse_lazy("produto_lista")

    @transaction.atomic
    def form_valid(self, form):
        self.object = form.save()
        saldo_inicial = form.cleaned_data.get("saldo_inicial")
        if saldo_inicial:
            # O saldo inicial entra como ENTRADA, para ficar rastreável no histórico.
            registrar_movimentacao(
                produto=self.object, tipo=Movimentacao.Tipo.ENTRADA, quantidade=saldo_inicial,
                usuario=self.request.user, observacao="Saldo inicial do cadastro",
            )
        messages.success(self.request, f'Produto "{self.object}" cadastrado.')
        return HttpResponseRedirect(self.get_success_url())


class ProdutoUpdateView(Permissao, UpdateView):
    permission_required = "estoque.change_produto"
    model = Produto
    form_class = ProdutoForm
    template_name = "estoque/produto_form.html"
    success_url = reverse_lazy("produto_lista")

    def form_valid(self, form):
        messages.success(self.request, f'Produto "{form.instance}" atualizado.')
        return super().form_valid(form)


# --------------------------------------------------------------------------
# Categorias e Setores (cadastros simples, mesma estrutura)
# --------------------------------------------------------------------------
class CadastroSimplesMixin:
    """Configuração comum: só muda o model, o form e os nomes das URLs."""

    model = None
    url_prefixo = None  # "categoria" ou "setor"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["meta"] = self.model._meta
        ctx["url_lista"] = f"{self.url_prefixo}_lista"
        ctx["url_novo"] = f"{self.url_prefixo}_novo"
        ctx["url_editar"] = f"{self.url_prefixo}_editar"
        ctx["url_alternar"] = f"{self.url_prefixo}_alternar"
        return ctx

    def get_success_url(self):
        return reverse(f"{self.url_prefixo}_lista")


class CadastroSimplesListView(Permissao, CadastroSimplesMixin, FiltroAtivoMixin, ListView):
    template_name = "estoque/cadastro_lista.html"
    context_object_name = "itens"
    paginate_by = ITENS_POR_PAGINA
    contar = None  # related_name para mostrar quantos produtos/movimentações usam o item

    def get_permission_required(self):
        return [f"estoque.change_{self.model._meta.model_name}"]

    def get_queryset(self):
        qs = self.filtrar_situacao(self.model.objects.annotate(uso=Count(self.contar)))
        termo = self.request.GET.get("q", "").strip()
        if termo:
            qs = qs.filter(nome__icontains=termo)
        return qs.order_by("nome")


class CadastroSimplesCreateView(Permissao, CadastroSimplesMixin, CreateView):
    template_name = "estoque/cadastro_form.html"

    def get_permission_required(self):
        return [f"estoque.add_{self.model._meta.model_name}"]

    def form_valid(self, form):
        messages.success(self.request, f'"{form.instance.nome}" cadastrado(a).')
        return super().form_valid(form)


class CadastroSimplesUpdateView(Permissao, CadastroSimplesMixin, UpdateView):
    template_name = "estoque/cadastro_form.html"

    def get_permission_required(self):
        return [f"estoque.change_{self.model._meta.model_name}"]

    def form_valid(self, form):
        messages.success(self.request, f'"{form.instance.nome}" atualizado(a).')
        return super().form_valid(form)


_CATEGORIA = {"model": Categoria, "form_class": CategoriaForm, "url_prefixo": "categoria"}
_SETOR = {"model": Setor, "form_class": SetorForm, "url_prefixo": "setor"}

categoria_lista = CadastroSimplesListView.as_view(model=Categoria, url_prefixo="categoria", contar="produtos")
categoria_novo = CadastroSimplesCreateView.as_view(**_CATEGORIA)
categoria_editar = CadastroSimplesUpdateView.as_view(**_CATEGORIA)
categoria_alternar = AlternarAtivoView.as_view(model=Categoria, url_lista="categoria_lista")

setor_lista = CadastroSimplesListView.as_view(model=Setor, url_prefixo="setor", contar="movimentacoes")
setor_novo = CadastroSimplesCreateView.as_view(**_SETOR)
setor_editar = CadastroSimplesUpdateView.as_view(**_SETOR)
setor_alternar = AlternarAtivoView.as_view(model=Setor, url_lista="setor_lista")

produto_alternar = AlternarAtivoView.as_view(model=Produto, url_lista="produto_lista")


# --------------------------------------------------------------------------
# Usuários (Administrador)
# --------------------------------------------------------------------------
class UsuarioAlvoMixin:
    """Só um superusuário pode alterar outro superusuário."""

    def get_object(self, queryset=None):
        alvo = get_object_or_404(User, pk=self.kwargs["pk"])
        if alvo.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Apenas o administrador principal pode alterar este usuário.")
        return alvo


class UsuarioListView(Permissao, ListView):
    permission_required = "auth.view_user"
    template_name = "estoque/usuario_lista.html"
    context_object_name = "usuarios"
    paginate_by = ITENS_POR_PAGINA

    def get_queryset(self):
        qs = User.objects.prefetch_related("groups").order_by("-is_active", "username")
        self.filtro = UsuarioFiltroForm(self.request.GET or None)
        if self.filtro.is_valid() and self.filtro.cleaned_data["q"]:
            t = self.filtro.cleaned_data["q"].strip()
            qs = qs.filter(Q(username__icontains=t) | Q(first_name__icontains=t) | Q(last_name__icontains=t))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["filtro"] = self.filtro
        total = len(acesso.TAREFAS)
        for u in ctx["usuarios"]:
            u.perfil = acesso.perfil_do_usuario(u)
            u.qtd_tarefas = len(acesso.tarefas_do_usuario(u))
            u.personalizado = acesso.tarefas_personalizadas(u, u.perfil)
        ctx["total_tarefas"] = total
        return ctx


class UsuarioCreateView(Permissao, CreateView):
    permission_required = ["auth.add_user", "auth.change_user"]
    form_class = UsuarioCriarForm
    template_name = "estoque/usuario_form.html"
    success_url = reverse_lazy("usuario_lista")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tarefas_por_perfil"] = acesso.TAREFAS_POR_PERFIL
        return ctx

    @transaction.atomic
    def form_valid(self, form):
        self.object = form.save()
        acesso.definir_perfil(self.object, form.cleaned_data["perfil"], form.cleaned_data["tarefas"])
        messages.success(self.request,
                         f'Usuário "{self.object.username}" criado como {form.cleaned_data["perfil"]}.')
        return HttpResponseRedirect(self.success_url)


class UsuarioUpdateView(Permissao, UsuarioAlvoMixin, UpdateView):
    permission_required = "auth.change_user"
    form_class = UsuarioEditarForm
    template_name = "estoque/usuario_form.html"
    # Não usar "user": esse nome é de quem está logado (barra superior).
    context_object_name = "usuario_editado"
    success_url = reverse_lazy("usuario_lista")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["editor"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tarefas_por_perfil"] = acesso.TAREFAS_POR_PERFIL
        return ctx

    @transaction.atomic
    def form_valid(self, form):
        self.object = form.save()
        # Superusuário mantém acesso total; os demais ficam com as tarefas marcadas.
        tarefas = None if self.object.is_superuser else form.cleaned_data["tarefas"]
        acesso.definir_perfil(self.object, form.cleaned_data["perfil"], tarefas)
        messages.success(self.request, f'Usuário "{self.object.username}" atualizado.')
        return HttpResponseRedirect(self.success_url)


class UsuarioSenhaView(Permissao, UsuarioAlvoMixin, FormView):
    permission_required = "auth.change_user"
    form_class = UsuarioSenhaForm
    template_name = "estoque/usuario_senha.html"
    success_url = reverse_lazy("usuario_lista")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        self.alvo = self.get_object()
        kwargs["user"] = self.alvo
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["alvo"] = self.alvo
        return ctx

    def form_valid(self, form):
        form.save()
        if self.alvo.pk == self.request.user.pk:
            update_session_auth_hash(self.request, self.alvo)  # não desloga a si mesmo
        messages.success(self.request, f'Senha de "{self.alvo.username}" alterada.')
        return super().form_valid(form)
