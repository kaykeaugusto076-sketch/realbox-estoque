"""
Testes do controle de insumos da Real Box.

Rodar:  python manage.py test
        python manage.py test estoque.tests.ServicoMovimentacaoTests   (só uma classe)

Organização:
- Modelos: status do estoque, normalização, constraints do banco, soft delete.
- Serviço: soma/subtração do saldo, bloqueio de saldo negativo, regras da saída.
- Concorrência: duas saídas simultâneas não deixam o saldo negativo.
- Formulários: vírgula decimal, duplicidades, regras de alerta ≥ mínimo.
- Permissões: o que cada perfil (Funcionário, Gestor, Administrador) pode acessar.
- Telas: painel, movimentar, histórico, cadastros e usuários de ponta a ponta.
- Comandos: configurar_grupos, criar_administrador, popular_demo.
"""

import io
import re
import os
import threading
from pathlib import Path
from decimal import Decimal as D
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from .acesso import (
    ADMINISTRADOR, FUNCIONARIO, GESTOR, PERMISSOES_POR_PERFIL, TAREFAS, TAREFAS_POR_PERFIL,
    definir_perfil, definir_tarefas, perfil_do_usuario, tarefas_do_usuario,
)
from .formatacao import formatar_qtd
from .forms import MovimentacaoForm, ProdutoForm
from .models import Categoria, Movimentacao, Produto, Setor, StatusEstoque
from .services import registrar_movimentacao

User = get_user_model()
SENHA = "Senha-De-Teste-123!"


# --------------------------------------------------------------------------
# Auxiliares
# --------------------------------------------------------------------------
def criar_usuario(username, perfil=None, **extra):
    u = User.objects.create_user(username, password=SENHA, **extra)
    if perfil:
        definir_perfil(u, perfil)
    return User.objects.get(pk=u.pk)  # recarrega, limpando o cache de permissões


def cliente(user=None):
    c = Client(HTTP_HOST="localhost")
    if user:
        c.force_login(user)
    return c


class BaseTestCase(TestCase):
    """Dados comuns: 1 categoria, 1 setor, 1 produto (mín 5 / alerta 10) e os três perfis."""

    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nome="Embalagens")
        cls.setor = Setor.objects.create(nome="Expedição")
        cls.produto = Produto.objects.create(
            codigo="CX-01", descricao="Caixa média", categoria=cls.categoria,
            localizacao="1A003", unidade_medida="UN", estoque_minimo=5, estoque_alerta=10,
        )
        cls.funcionario = criar_usuario("joao", FUNCIONARIO, first_name="João")
        cls.gestor = criar_usuario("renan", GESTOR, first_name="Renan")
        cls.admin = criar_usuario("adm", ADMINISTRADOR)
        cls.sem_perfil = criar_usuario("visitante")

    def entrada(self, qtd, produto=None, usuario=None):
        return registrar_movimentacao(produto=produto or self.produto, tipo="ENTRADA",
                                      quantidade=D(str(qtd)), usuario=usuario or self.funcionario)

    def saida(self, qtd, produto=None, usuario=None, **extra):
        dados = {"setor": self.setor, "pessoa_retirou": "Carlos", **extra}
        return registrar_movimentacao(produto=produto or self.produto, tipo="SAIDA",
                                      quantidade=D(str(qtd)), usuario=usuario or self.funcionario, **dados)

    def saldo(self, produto=None):
        return Produto.objects.get(pk=(produto or self.produto).pk).saldo_atual


# --------------------------------------------------------------------------
# Modelos
# --------------------------------------------------------------------------
class StatusEstoqueTests(BaseTestCase):
    """URGENTE se saldo ≤ mínimo; AVISO se saldo ≤ alerta; senão OK."""

    def test_status_por_faixa_de_saldo(self):
        casos = [("0", "URGENTE"), ("4.999", "URGENTE"), ("5", "URGENTE"), ("5.001", "AVISO"),
                 ("10", "AVISO"), ("10.001", "OK"), ("500", "OK")]
        for saldo, esperado in casos:
            with self.subTest(saldo=saldo):
                self.produto.saldo_atual = D(saldo)
                self.assertEqual(self.produto.status_estoque, esperado)

    def test_cor_do_status(self):
        cores = {"0": "danger", "8": "warning", "50": "success"}
        for saldo, cor in cores.items():
            self.produto.saldo_atual = D(saldo)
            self.assertEqual(self.produto.status_cor, cor)

    def test_status_calculado_no_banco_igual_ao_python(self):
        for i, saldo in enumerate(["0", "5", "7", "10", "11", "100"]):
            Produto.objects.create(codigo=f"T{i}", descricao="t", categoria=self.categoria,
                                   saldo_atual=D(saldo), estoque_minimo=5, estoque_alerta=10)
        for p in Produto.objects.com_status():
            with self.subTest(codigo=p.codigo):
                self.assertEqual(p.status, p.status_estoque)

    def test_minimo_igual_alerta(self):
        p = Produto(saldo_atual=D("3"), estoque_minimo=D("3"), estoque_alerta=D("3"))
        self.assertEqual(p.status_estoque, StatusEstoque.URGENTE)
        p.saldo_atual = D("4")
        self.assertEqual(p.status_estoque, StatusEstoque.OK)


class ModeloTests(BaseTestCase):
    def test_codigo_e_localizacao_em_maiusculas(self):
        p = Produto.objects.create(codigo="  ab-1 ", descricao="x", localizacao=" 2b004 ",
                                   categoria=self.categoria)
        self.assertEqual((p.codigo, p.localizacao), ("AB-1", "2B004"))

    def test_banco_bloqueia_saldo_negativo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Produto.objects.filter(pk=self.produto.pk).update(saldo_atual=-1)

    def test_banco_bloqueia_alerta_menor_que_minimo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Produto.objects.filter(pk=self.produto.pk).update(estoque_alerta=1)

    def test_clean_valida_alerta_menor_que_minimo(self):
        p = Produto(codigo="X", descricao="x", categoria=self.categoria, estoque_minimo=5, estoque_alerta=2)
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("estoque_alerta", ctx.exception.message_dict)

    def test_banco_bloqueia_quantidade_zero(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movimentacao.objects.create(produto=self.produto, tipo="ENTRADA", quantidade=0,
                                        usuario_operador=self.funcionario)

    def test_banco_bloqueia_saida_sem_setor_ou_pessoa(self):
        for extra in ({"pessoa_retirou": "Ana"}, {"setor": self.setor}):
            with self.subTest(extra=extra), self.assertRaises(IntegrityError), transaction.atomic():
                Movimentacao.objects.create(produto=self.produto, tipo="SAIDA", quantidade=1,
                                            usuario_operador=self.funcionario, **extra)

    def test_soft_delete(self):
        with self.assertRaises(ValidationError):
            self.categoria.delete()
        self.categoria.inativar()
        self.assertFalse(Categoria.objects.get(pk=self.categoria.pk).ativo)
        self.assertFalse(Categoria.ativos.filter(pk=self.categoria.pk).exists())
        self.categoria.ativar()
        self.assertTrue(Categoria.ativos.filter(pk=self.categoria.pk).exists())

    def test_categoria_em_uso_protegida(self):
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            Categoria.objects.filter(pk=self.categoria.pk).delete()


class FormatacaoTests(TestCase):
    def test_formatar_qtd(self):
        casos = {D("20.000"): "20", D("2.500"): "2,5", D("1234.5"): "1.234,5",
                 D("0.001"): "0,001", D("0"): "0", None: ""}
        for valor, esperado in casos.items():
            with self.subTest(valor=valor):
                self.assertEqual(formatar_qtd(valor), esperado)


# --------------------------------------------------------------------------
# Serviço de movimentação (regras do saldo)
# --------------------------------------------------------------------------
class ServicoMovimentacaoTests(BaseTestCase):
    def test_entrada_soma_ao_saldo(self):
        mov = self.entrada(20)
        self.assertEqual(self.saldo(), D("20"))
        self.assertEqual(mov.saldo_apos, D("20"))
        self.assertEqual(mov.usuario_operador, self.funcionario)

    def test_saida_subtrai_do_saldo(self):
        self.entrada(20)
        mov = self.saida("2.5")
        self.assertEqual(self.saldo(), D("17.5"))
        self.assertEqual(mov.saldo_apos, D("17.5"))
        self.assertEqual(mov.quantidade_com_sinal, D("-2.5"))

    def test_devolucao_soma_ao_saldo(self):
        self.entrada(10)
        self.saida(4)
        registrar_movimentacao(produto=self.produto, tipo="DEVOLUCAO", quantidade=D("1"),
                               usuario=self.funcionario, motivo="Sobra")
        self.assertEqual(self.saldo(), D("7"))

    def test_devolucao_sem_motivo_e_recusada(self):
        self.entrada(10)
        with self.assertRaises(ValidationError) as ctx:
            registrar_movimentacao(produto=self.produto, tipo="DEVOLUCAO", quantidade=D("1"),
                                   usuario=self.funcionario, motivo="   ")
        self.assertIn("motivo", ctx.exception.message_dict)
        self.assertEqual(self.saldo(), D("10"))

    def test_saida_maior_que_saldo_e_bloqueada(self):
        self.entrada(5)
        with self.assertRaises(ValidationError) as ctx:
            self.saida(6)
        self.assertIn("Saldo insuficiente", str(ctx.exception.message_dict["quantidade"]))
        self.assertEqual(self.saldo(), D("5"))                     # saldo intacto
        self.assertEqual(Movimentacao.objects.filter(tipo="SAIDA").count(), 0)  # nada gravado

    def test_saida_de_todo_o_saldo_e_permitida(self):
        self.entrada(5)
        self.saida(5)
        self.assertEqual(self.saldo(), D("0"))

    def test_saida_exige_setor_e_pessoa(self):
        self.entrada(10)
        with self.assertRaises(ValidationError) as ctx:
            registrar_movimentacao(produto=self.produto, tipo="SAIDA", quantidade=D("1"),
                                   usuario=self.funcionario, pessoa_retirou="   ")
        self.assertEqual(set(ctx.exception.message_dict), {"setor", "pessoa_retirou"})
        self.assertEqual(self.saldo(), D("10"))

    def test_quantidade_deve_ser_positiva(self):
        for qtd in ("0", "-3"):
            with self.subTest(qtd=qtd), self.assertRaises(ValidationError):
                registrar_movimentacao(produto=self.produto, tipo="ENTRADA", quantidade=D(qtd),
                                       usuario=self.funcionario)
        self.assertEqual(self.saldo(), D("0"))

    def test_produto_inativo_nao_movimenta(self):
        self.produto.inativar()
        with self.assertRaises(ValidationError) as ctx:
            self.entrada(1)
        self.assertIn("produto", ctx.exception.message_dict)

    def test_aceita_id_do_produto(self):
        registrar_movimentacao(produto=self.produto.pk, tipo="ENTRADA", quantidade=D("3"),
                               usuario=self.funcionario)
        self.assertEqual(self.saldo(), D("3"))

    def test_sequencia_mantem_historico_consistente(self):
        self.entrada(100)
        for _ in range(7):
            self.saida(3)
        movs = list(Movimentacao.objects.order_by("id"))
        self.assertEqual(movs[-1].saldo_apos, self.saldo())
        self.assertEqual(sum(m.quantidade_com_sinal for m in movs), self.saldo())


class ConcorrenciaTests(TransactionTestCase):
    """
    Usa conexões reais em paralelo (TransactionTestCase): prova que o
    select_for_update impede que duas saídas simultâneas deixem o saldo negativo.
    """

    def test_duas_saidas_simultaneas_so_uma_passa(self):
        cat = Categoria.objects.create(nome="C")
        setor = Setor.objects.create(nome="S")
        u = User.objects.create_user("t")
        p = Produto.objects.create(codigo="P", descricao="p", categoria=cat, saldo_atual=10)
        barreira = threading.Barrier(2)
        resultados = []

        def saida():
            try:
                barreira.wait()
                registrar_movimentacao(produto=p.pk, tipo="SAIDA", quantidade=D("6"), usuario=u,
                                       setor=setor, pessoa_retirou="X")
                resultados.append("ok")
            except ValidationError:
                resultados.append("bloqueada")
            finally:
                connection.close()

        threads = [threading.Thread(target=saida) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        p.refresh_from_db()
        self.assertEqual(sorted(resultados), ["bloqueada", "ok"])
        self.assertEqual(p.saldo_atual, D("4"))
        self.assertEqual(Movimentacao.objects.count(), 1)

    def test_entradas_simultaneas_nao_perdem_atualizacao(self):
        cat = Categoria.objects.create(nome="C")
        u = User.objects.create_user("t")
        p = Produto.objects.create(codigo="P", descricao="p", categoria=cat)
        n = 8
        barreira = threading.Barrier(n)

        def entrada():
            try:
                barreira.wait()
                registrar_movimentacao(produto=p.pk, tipo="ENTRADA", quantidade=D("1"), usuario=u)
            finally:
                connection.close()

        threads = [threading.Thread(target=entrada) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        p.refresh_from_db()
        self.assertEqual(p.saldo_atual, D(n))


# --------------------------------------------------------------------------
# Formulários
# --------------------------------------------------------------------------
class FormularioTests(BaseTestCase):
    def test_quantidade_aceita_virgula_e_ponto(self):
        for texto in ("2,5", "2.5"):
            with self.subTest(texto=texto):
                f = MovimentacaoForm({"tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": texto})
                self.assertTrue(f.is_valid(), f.errors)
                self.assertEqual(f.cleaned_data["quantidade"], D("2.5"))

    def test_movimentacao_form_nao_lista_produto_inativo(self):
        self.produto.inativar()
        f = MovimentacaoForm({"tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": "1"})
        self.assertIn("produto", f.errors)

    def test_produto_form_codigo_duplicado_ignorando_maiusculas(self):
        f = ProdutoForm({"codigo": "cx-01", "descricao": "x", "categoria": self.categoria.pk,
                         "unidade_medida": "UN", "estoque_minimo": "0", "estoque_alerta": "0"})
        self.assertIn("codigo", f.errors)

    def test_produto_form_alerta_menor_que_minimo(self):
        f = ProdutoForm({"codigo": "N1", "descricao": "x", "categoria": self.categoria.pk,
                         "unidade_medida": "UN", "estoque_minimo": "5", "estoque_alerta": "4"})
        self.assertIn("estoque_alerta", f.errors)

    def test_produto_form_edicao_mantem_categoria_inativa(self):
        self.categoria.inativar()
        f = ProdutoForm(instance=self.produto)
        self.assertIn(self.categoria, f.fields["categoria"].queryset)
        self.assertNotIn("saldo_inicial", f.fields)  # saldo não se edita na mão

    def test_campo_com_erro_recebe_classe_is_invalid(self):
        f = MovimentacaoForm({"tipo": "SAIDA", "produto": self.produto.pk, "quantidade": "1"})
        self.assertFalse(f.is_valid())
        self.assertIn("is-invalid", f.fields["setor"].widget.attrs["class"])


# --------------------------------------------------------------------------
# Perfis e permissões
# --------------------------------------------------------------------------
class PerfisTests(BaseTestCase):
    def test_grupos_so_guardam_o_nome_do_perfil(self):
        for nome in PERMISSOES_POR_PERFIL:
            self.assertEqual(Group.objects.get(name=nome).permissions.count(), 0, nome)

    def test_perfil_recebe_as_permissoes_das_tarefas_padrao(self):
        for nome, perms in PERMISSOES_POR_PERFIL.items():
            with self.subTest(perfil=nome):
                u = criar_usuario(f"u-{len(perms)}", nome)
                self.assertEqual(u.get_all_permissions(), set(perms))
                self.assertEqual(tarefas_do_usuario(u), TAREFAS_POR_PERFIL[nome])

    def test_definir_tarefas_libera_e_bloqueia(self):
        u = criar_usuario("y", FUNCIONARIO)
        definir_tarefas(u, ["movimentar", "produtos"])
        u = User.objects.get(pk=u.pk)
        self.assertFalse(u.has_perm("estoque.view_produto"))      # painel bloqueado
        self.assertTrue(u.has_perm("estoque.add_movimentacao"))
        self.assertTrue(u.has_perm("estoque.change_produto"))     # produtos liberado
        self.assertEqual(tarefas_do_usuario(u), ["movimentar", "produtos"])
        with self.assertRaises(ValueError):
            definir_tarefas(u, ["voar"])

    def test_superusuario_tem_todas_as_tarefas(self):
        u = User.objects.create_superuser("root", password=SENHA)
        self.assertEqual(tarefas_do_usuario(u), [t.codigo for t in TAREFAS])

    def test_perfil_do_usuario(self):
        self.assertEqual(perfil_do_usuario(self.funcionario), FUNCIONARIO)
        self.assertEqual(perfil_do_usuario(self.gestor), GESTOR)
        self.assertEqual(perfil_do_usuario(self.admin), ADMINISTRADOR)
        self.assertIsNone(perfil_do_usuario(self.sem_perfil))

    def test_definir_perfil_troca_grupo_e_acesso_ao_admin(self):
        u = criar_usuario("x", ADMINISTRADOR)
        self.assertTrue(u.is_staff)
        definir_perfil(u, FUNCIONARIO)
        u = User.objects.get(pk=u.pk)
        self.assertEqual(list(u.groups.values_list("name", flat=True)), [FUNCIONARIO])
        self.assertFalse(u.is_staff)
        with self.assertRaises(ValueError):
            definir_perfil(u, "Chefe")

    def test_matriz_de_acesso_por_perfil(self):
        """Status HTTP esperado para (Funcionário, Gestor, Administrador, sem perfil)."""
        p, j = self.produto.pk, self.funcionario.pk
        matriz = {
            "/": (200, 200, 200, 403),
            "/movimentar/": (200, 200, 200, 403),
            "/historico/": (200, 200, 200, 403),
            "/produtos/": (403, 200, 200, 403),
            "/produtos/novo/": (403, 200, 200, 403),
            f"/produtos/{p}/editar/": (403, 200, 200, 403),
            "/categorias/": (403, 200, 200, 403),
            "/categorias/nova/": (403, 200, 200, 403),
            "/setores/": (403, 200, 200, 403),
            "/setores/novo/": (403, 200, 200, 403),
            "/usuarios/": (403, 403, 200, 403),
            "/usuarios/novo/": (403, 403, 200, 403),
            f"/usuarios/{j}/editar/": (403, 403, 200, 403),
            f"/usuarios/{j}/senha/": (403, 403, 200, 403),
        }
        quem = [self.funcionario, self.gestor, self.admin, self.sem_perfil]
        for url, esperados in matriz.items():
            for user, esperado in zip(quem, esperados):
                with self.subTest(url=url, usuario=user.username):
                    self.assertEqual(cliente(user).get(url).status_code, esperado)

    def test_anonimo_vai_para_login(self):
        for url in ("/", "/movimentar/", "/historico/", "/produtos/", "/usuarios/"):
            with self.subTest(url=url):
                r = cliente().get(url)
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r["Location"].startswith("/login/?next="))

    def test_menu_mostra_so_o_permitido(self):
        html = cliente(self.funcionario).get("/").content.decode()
        self.assertIn(reverse("movimentar"), html)
        self.assertNotIn(reverse("produto_lista"), html)
        self.assertNotIn(reverse("usuario_lista"), html)
        html = cliente(self.admin).get("/").content.decode()
        self.assertIn(reverse("usuario_lista"), html)

    def test_funcionario_nao_inativa_produto(self):
        r = cliente(self.funcionario).post(reverse("produto_alternar", args=[self.produto.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Produto.objects.get(pk=self.produto.pk).ativo)


# --------------------------------------------------------------------------
# Autenticação
# --------------------------------------------------------------------------
class LoginTests(BaseTestCase):
    def test_login_e_logout(self):
        c = cliente()
        r = c.post("/login/", {"username": "joao", "password": SENHA})
        self.assertRedirects(r, "/")
        self.assertEqual(c.get("/logout/").status_code, 405)  # logout só por POST
        self.assertRedirects(c.post("/logout/"), "/login/", fetch_redirect_response=False)
        self.assertEqual(c.get("/").status_code, 302)

    def test_senha_errada(self):
        r = cliente().post("/login/", {"username": "joao", "password": "errada"})
        self.assertContains(r, "Usuário ou senha incorretos.")

    def test_usuario_inativo_nao_entra(self):
        User.objects.filter(pk=self.funcionario.pk).update(is_active=False)
        r = cliente().post("/login/", {"username": "joao", "password": SENHA})
        self.assertEqual(r.status_code, 200)

    def test_usuario_sem_perfil_ve_orientacao(self):
        r = cliente(self.sem_perfil).get("/")
        self.assertContains(r, "ainda não tem acesso ao painel", status_code=403)

    def test_sem_painel_vai_para_primeira_tela_liberada(self):
        u = criar_usuario("so-mov", FUNCIONARIO)
        definir_tarefas(u, ["movimentar"])
        r = cliente(User.objects.get(pk=u.pk)).get("/")
        self.assertRedirects(r, "/movimentar/", fetch_redirect_response=False)


# --------------------------------------------------------------------------
# Telas (ponta a ponta)
# --------------------------------------------------------------------------
class PainelTests(BaseTestCase):
    def setUp(self):
        Produto.objects.create(codigo="FT-01", descricao="Fita adesiva", categoria=self.categoria,
                               localizacao="2A001", saldo_atual=50, estoque_minimo=1, estoque_alerta=2)
        Produto.objects.create(codigo="LV-01", descricao="Luva", categoria=self.categoria,
                               saldo_atual=8, estoque_minimo=5, estoque_alerta=10)
        Produto.objects.create(codigo="OLD", descricao="Inativo", categoria=self.categoria, ativo=False)

    def test_cards_contam_so_ativos(self):
        r = cliente(self.funcionario).get("/")
        self.assertEqual(r.context["cards"], {"total": 3, "ok": 1, "aviso": 1, "urgente": 1})

    def test_filtros(self):
        c = cliente(self.funcionario)
        casos = {"status=URGENTE": ["CX-01"], "status=AVISO": ["LV-01"], "q=fita": ["FT-01"],
                 "q=2a001": ["FT-01"], f"categoria={self.categoria.pk}&status=OK": ["FT-01"]}
        for qs, esperado in casos.items():
            with self.subTest(filtro=qs):
                r = c.get(f"/?{qs}")
                self.assertEqual([p.codigo for p in r.context["produtos"]], esperado)

    def test_badges_e_atalho_de_movimentacao(self):
        r = cliente(self.funcionario).get("/")
        self.assertContains(r, "status-danger")
        self.assertContains(r, f"?produto={self.produto.pk}&tipo=SAIDA")


class MovimentarViewTests(BaseTestCase):
    def test_get_preenche_produto_e_tipo(self):
        r = cliente(self.funcionario).get(f"/movimentar/?produto={self.produto.pk}&tipo=ENTRADA")
        self.assertEqual(r.context["form"].initial, {"tipo": "ENTRADA", "produto": str(self.produto.pk)})

    def test_entrada_com_virgula(self):
        r = cliente(self.funcionario).post("/movimentar/", {
            "tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": "10,5"})
        self.assertRedirects(r, "/movimentar/?tipo=ENTRADA", fetch_redirect_response=False)
        self.assertEqual(self.saldo(), D("10.5"))

    def test_entrada_esconde_e_descarta_setor_e_pessoa(self):
        c = cliente(self.funcionario)
        r = c.get("/movimentar/?tipo=ENTRADA")
        self.assertContains(r, 'class="row d-none" id="campos-saida"')
        c.post("/movimentar/", {"tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": "4",
                                "setor": self.setor.pk, "pessoa_retirou": "Ana"})
        mov = Movimentacao.objects.latest("pk")
        self.assertIsNone(mov.setor)
        self.assertEqual(mov.pessoa_retirou, "")
        self.assertEqual(self.saldo(), D("4"))

    def test_saida_mostra_setor_e_pessoa(self):
        r = cliente(self.funcionario).get("/movimentar/?tipo=SAIDA")
        self.assertContains(r, 'class="row" id="campos-saida"')
        self.assertContains(r, 'class="col-sm-6" id="col-pessoa"')
        self.assertContains(r, 'class="col-sm-6 d-none" id="col-motivo"')

    def test_devolucao_mostra_motivo_no_lugar_da_pessoa(self):
        r = cliente(self.funcionario).get("/movimentar/?tipo=DEVOLUCAO")
        self.assertContains(r, 'class="col-sm-6 d-none" id="col-pessoa"')
        self.assertContains(r, 'class="col-sm-6" id="col-motivo"')

    def test_devolucao_exige_motivo(self):
        r = cliente(self.funcionario).post("/movimentar/", {
            "tipo": "DEVOLUCAO", "produto": self.produto.pk, "quantidade": "2"})
        self.assertContains(r, "Na devolução, informe o motivo.")
        self.assertEqual(self.saldo(), D("0"))

    def test_devolucao_grava_motivo_e_descarta_pessoa(self):
        cliente(self.funcionario).post("/movimentar/", {
            "tipo": "DEVOLUCAO", "produto": self.produto.pk, "quantidade": "2",
            "setor": self.setor.pk, "pessoa_retirou": "Ana", "motivo": " Sobra da produção "})
        mov = Movimentacao.objects.latest("pk")
        self.assertEqual(mov.motivo, "Sobra da produção")
        self.assertEqual(mov.pessoa_retirou, "")
        self.assertEqual(mov.setor, self.setor)
        self.assertEqual(self.saldo(), D("2"))

    def test_saida_maior_que_saldo_mostra_mensagem(self):
        self.entrada(3)
        r = cliente(self.funcionario).post("/movimentar/", {
            "tipo": "SAIDA", "produto": self.produto.pk, "quantidade": "5",
            "setor": self.setor.pk, "pessoa_retirou": "Ana"})
        self.assertContains(r, "Saldo insuficiente. Disponível: 3 UN; solicitado: 5.")
        self.assertEqual(self.saldo(), D("3"))

    def test_saida_sem_setor_e_pessoa(self):
        self.entrada(3)
        r = cliente(self.funcionario).post("/movimentar/", {
            "tipo": "SAIDA", "produto": self.produto.pk, "quantidade": "1"})
        self.assertContains(r, "informe o setor")
        self.assertContains(r, "informe quem retirou")

    def test_aviso_quando_fica_urgente(self):
        self.entrada(6)
        r = cliente(self.funcionario).post("/movimentar/", {
            "tipo": "SAIDA", "produto": self.produto.pk, "quantidade": "2",
            "setor": self.setor.pk, "pessoa_retirou": "Ana"}, follow=True)
        msgs = [str(m) for m in r.context["messages"]]
        self.assertTrue(any("URGENTE" in m for m in msgs), msgs)

    def test_next_externo_e_ignorado(self):
        c = cliente(self.funcionario)
        r = c.post("/movimentar/", {"tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": "1",
                                    "next": "https://malicioso.example/"})
        self.assertEqual(r["Location"], "/movimentar/?tipo=ENTRADA")
        r = c.get("/movimentar/?next=javascript:alert(1)")
        self.assertEqual(r.context["next"], "")
        r = c.post("/movimentar/", {"tipo": "ENTRADA", "produto": self.produto.pk, "quantidade": "1",
                                    "next": "/?status=URGENTE"})
        self.assertEqual(r["Location"], "/?status=URGENTE")


class HistoricoViewTests(BaseTestCase):
    def setUp(self):
        self.entrada(20, usuario=self.gestor)
        self.saida(2, usuario=self.funcionario)
        self.saida(3, usuario=self.gestor)

    def test_funcionario_ve_so_o_proprio(self):
        r = cliente(self.funcionario).get("/historico/")
        self.assertEqual({m.usuario_operador_id for m in r.context["movimentacoes"]}, {self.funcionario.pk})
        self.assertContains(r, "apenas os lançamentos feitos por você")

    def test_gestor_ve_tudo_e_filtra(self):
        c = cliente(self.gestor)
        self.assertEqual(len(c.get("/historico/").context["movimentacoes"]), 3)
        self.assertEqual(len(c.get("/historico/?tipo=SAIDA").context["movimentacoes"]), 2)
        self.assertEqual(len(c.get(f"/historico/?setor={self.setor.pk}").context["movimentacoes"]), 2)
        self.assertEqual(len(c.get("/historico/?produto=caixa").context["movimentacoes"]), 3)
        self.assertEqual(len(c.get("/historico/?produto=inexistente").context["movimentacoes"]), 0)

    def test_filtro_de_datas(self):
        c = cliente(self.gestor)
        self.assertEqual(len(c.get("/historico/?data_inicio=2000-01-01").context["movimentacoes"]), 3)
        self.assertEqual(len(c.get("/historico/?data_fim=2000-01-01").context["movimentacoes"]), 0)
        r = c.get("/historico/?data_inicio=2030-01-02&data_fim=2030-01-01")
        self.assertIn("data_fim", r.context["filtro"].errors)

    def test_exportar_csv(self):
        r = cliente(self.gestor).get("/historico/?exportar=csv&tipo=SAIDA")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        linhas = r.content.decode("utf-8-sig").strip().splitlines()
        self.assertEqual(len(linhas), 3)  # cabeçalho + 2 saídas
        self.assertTrue(linhas[0].startswith("Data/hora;Tipo;Código"))


class CadastroViewTests(BaseTestCase):
    def test_criar_produto_com_saldo_inicial_gera_entrada(self):
        r = cliente(self.gestor).post("/produtos/novo/", {
            "codigo": "ab-9", "descricao": "Abraçadeira", "categoria": self.categoria.pk,
            "localizacao": "6a001", "unidade_medida": "PC",
            "estoque_minimo": "10", "estoque_alerta": "20", "saldo_inicial": "150"})
        self.assertRedirects(r, "/produtos/", fetch_redirect_response=False)
        p = Produto.objects.get(codigo="AB-9")
        self.assertEqual((p.localizacao, p.saldo_atual), ("6A001", D("150")))
        mov = p.movimentacoes.get()
        self.assertEqual((mov.tipo, mov.usuario_operador), ("ENTRADA", self.gestor))

    def test_editar_produto_nao_altera_saldo(self):
        self.entrada(7)
        cliente(self.gestor).post(f"/produtos/{self.produto.pk}/editar/", {
            "codigo": "CX-01", "descricao": "Caixa média nova", "categoria": self.categoria.pk,
            "unidade_medida": "UN", "estoque_minimo": "5", "estoque_alerta": "10",
            "saldo_atual": "999", "saldo_inicial": "999"})
        p = Produto.objects.get(pk=self.produto.pk)
        self.assertEqual((p.descricao, p.saldo_atual), ("Caixa média nova", D("7")))

    def test_inativar_e_reativar(self):
        c = cliente(self.gestor)
        url = reverse("produto_alternar", args=[self.produto.pk])
        self.assertEqual(c.get(url).status_code, 405)  # só POST
        c.post(url)
        self.assertFalse(Produto.objects.get(pk=self.produto.pk).ativo)
        c.post(url)
        self.assertTrue(Produto.objects.get(pk=self.produto.pk).ativo)

    def test_lista_por_situacao(self):
        Setor.objects.create(nome="Antigo", ativo=False)
        c = cliente(self.gestor)
        self.assertEqual([s.nome for s in c.get("/setores/").context["itens"]], ["Expedição"])
        self.assertEqual([s.nome for s in c.get("/setores/?situacao=inativos").context["itens"]], ["Antigo"])
        self.assertEqual(len(c.get("/setores/?situacao=todos").context["itens"]), 2)

    def test_nome_duplicado(self):
        r = cliente(self.gestor).post("/categorias/nova/", {"nome": "  EMBALAGENS "})
        self.assertContains(r, "Já existe")
        r = cliente(self.gestor).post("/setores/novo/", {"nome": "Produção  Linha 2"})
        self.assertRedirects(r, "/setores/", fetch_redirect_response=False)
        self.assertTrue(Setor.objects.filter(nome="Produção Linha 2").exists())


class UsuarioViewTests(BaseTestCase):
    def test_editar_usuario_mantem_quem_esta_logado_na_barra(self):
        r = cliente(self.admin).get(f"/usuarios/{self.funcionario.pk}/editar/")
        self.assertEqual(r.context["user"], self.admin)
        self.assertEqual(r.context["object"], self.funcionario)

    def test_tela_lista_todas_as_tarefas_com_chave(self):
        r = cliente(self.admin).get(f"/usuarios/{self.funcionario.pk}/editar/")
        for t in TAREFAS:
            self.assertContains(r, t.titulo)
            self.assertContains(r, f'id="tarefa-{t.codigo}"')
        # Funcionário: painel e movimentar ligados; histórico completo desligado.
        self.assertContains(r, 'value="movimentar" id="tarefa-movimentar"\n                       checked')
        self.assertNotContains(r, 'value="historico" id="tarefa-historico"\n                       checked')

    def test_admin_libera_e_bloqueia_tarefas_ao_salvar(self):
        r = cliente(self.admin).post(f"/usuarios/{self.funcionario.pk}/editar/", {
            "first_name": "João", "last_name": "", "perfil": FUNCIONARIO, "is_active": "on",
            "tarefas": ["estoque", "historico", "produtos"]})
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        joao = User.objects.get(pk=self.funcionario.pk)
        self.assertEqual(tarefas_do_usuario(joao), ["estoque", "historico", "produtos"])
        self.assertFalse(joao.has_perm("estoque.add_movimentacao"))
        # Efeito real: perdeu Movimentar e ganhou Produtos.
        c = cliente(joao)
        self.assertEqual(c.get("/movimentar/").status_code, 403)
        self.assertEqual(c.get("/produtos/").status_code, 200)
        # A lista mostra que ele foge do padrão do perfil.
        self.assertContains(cliente(self.admin).get("/usuarios/"), "personalizado")

    def test_admin_nao_bloqueia_a_propria_gestao_de_usuarios(self):
        admin2 = criar_usuario("admin2", ADMINISTRADOR)
        r = cliente(admin2).post(f"/usuarios/{admin2.pk}/editar/", {
            "first_name": "", "last_name": "", "perfil": ADMINISTRADOR, "is_active": "on",
            "tarefas": ["estoque"]})
        self.assertContains(r, "Você não pode bloquear a sua própria tarefa")
        self.assertIn("usuarios", tarefas_do_usuario(User.objects.get(pk=admin2.pk)))

    def test_criar_usuario_com_tarefas_escolhidas(self):
        cliente(self.admin).post("/usuarios/novo/", {
            "username": "bia", "first_name": "Bia", "last_name": "", "perfil": FUNCIONARIO,
            "password1": SENHA, "password2": SENHA, "tarefas": ["movimentar"]})
        self.assertEqual(tarefas_do_usuario(User.objects.get(username="bia")), ["movimentar"])

    def test_superusuario_aparece_com_acesso_total(self):
        root = User.objects.create_superuser("root", password=SENHA)
        r = cliente(root).get(f"/usuarios/{root.pk}/editar/")
        self.assertContains(r, "administrador principal")
        html = r.content.decode()
        chaves = re.findall(r'<input class="form-check-input tarefa-chave".*?>', html, re.S)
        self.assertEqual(len(chaves), len(TAREFAS))
        self.assertTrue(all("checked" in c and "disabled" in c for c in chaves))

    def test_formularios_de_usuario_nao_pedem_email(self):
        c = cliente(self.admin)
        for url in ("/usuarios/novo/", f"/usuarios/{self.funcionario.pk}/editar/"):
            with self.subTest(url=url):
                r = c.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertNotIn("email", r.context["form"].fields)
                self.assertNotContains(r, 'name="email"')

    def test_admin_cria_usuario_com_perfil(self):
        r = cliente(self.admin).post("/usuarios/novo/", {
            "username": "maria", "first_name": "Maria", "last_name": "",
            "perfil": GESTOR, "password1": SENHA, "password2": SENHA})
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        maria = User.objects.get(username="maria")
        self.assertEqual(perfil_do_usuario(maria), GESTOR)
        self.assertTrue(cliente().login(username="maria", password=SENHA))

    def test_admin_cria_usuario_com_senha_simples(self):
        r = cliente(self.admin).post("/usuarios/novo/", {
            "username": "ze", "perfil": FUNCIONARIO, "password1": "1234", "password2": "1234"})
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.assertTrue(cliente().login(username="ze", password="1234"))

    def test_admin_troca_para_senha_simples(self):
        r = cliente(self.admin).post(f"/usuarios/{self.funcionario.pk}/senha/",
                                     {"new_password1": "1", "new_password2": "1"})
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.assertTrue(cliente().login(username="joao", password="1"))

    def test_username_duplicado_ignorando_maiusculas(self):
        r = cliente(self.admin).post("/usuarios/novo/", {
            "username": "JOAO", "perfil": FUNCIONARIO, "password1": SENHA, "password2": SENHA})
        self.assertContains(r, "já está em uso")

    def test_admin_promove_e_desativa(self):
        c = cliente(self.admin)
        c.post(f"/usuarios/{self.funcionario.pk}/editar/", {
            "first_name": "João", "last_name": "", "perfil": GESTOR, "is_active": "on"})
        self.assertEqual(perfil_do_usuario(User.objects.get(pk=self.funcionario.pk)), GESTOR)
        c.post(f"/usuarios/{self.funcionario.pk}/editar/", {
            "first_name": "João", "last_name": "", "perfil": GESTOR})
        self.assertFalse(User.objects.get(pk=self.funcionario.pk).is_active)

    def test_admin_nao_se_tranca_para_fora(self):
        r = cliente(self.admin).post(f"/usuarios/{self.admin.pk}/editar/", {
            "first_name": "", "last_name": "", "perfil": FUNCIONARIO})
        self.assertContains(r, "Você não pode desativar o seu próprio usuário.")
        self.assertContains(r, "Você não pode remover o seu próprio perfil de Administrador.")
        self.assertEqual(perfil_do_usuario(User.objects.get(pk=self.admin.pk)), ADMINISTRADOR)

    def test_admin_troca_senha(self):
        nova = "Nova-Senha-Forte-987!"
        r = cliente(self.admin).post(f"/usuarios/{self.funcionario.pk}/senha/",
                                     {"new_password1": nova, "new_password2": nova})
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.assertTrue(cliente().login(username="joao", password=nova))

    def test_admin_troca_a_propria_senha_sem_ser_deslogado(self):
        nova = "Nova-Senha-Forte-987!"
        c = cliente(self.admin)
        c.post(f"/usuarios/{self.admin.pk}/senha/", {"new_password1": nova, "new_password2": nova})
        self.assertEqual(c.get("/usuarios/").status_code, 200)

    def test_admin_comum_nao_altera_superusuario(self):
        su = User.objects.create_superuser("root", password=SENHA)
        c = cliente(self.admin)
        self.assertEqual(c.get(f"/usuarios/{su.pk}/editar/").status_code, 403)
        self.assertEqual(c.get(f"/usuarios/{su.pk}/senha/").status_code, 403)
        self.assertEqual(cliente(su).get(f"/usuarios/{self.admin.pk}/editar/").status_code, 200)


@override_settings(DEBUG=False)
class PaginasDeErroTests(BaseTestCase):
    def test_404_personalizado(self):
        self.assertContains(cliente(self.funcionario).get("/nao-existe/"), "Página não encontrada",
                            status_code=404)

    def test_403_personalizado(self):
        self.assertContains(cliente(self.funcionario).get("/usuarios/"), "Acesso negado", status_code=403)


# --------------------------------------------------------------------------
# Django Admin: usuários com tarefas liga/desliga
# --------------------------------------------------------------------------
class AdminUsuariosTests(BaseTestCase):
    def test_lista_de_usuarios_no_admin(self):
        r = cliente(self.admin).get("/admin/auth/user/")
        self.assertContains(r, "joao")
        self.assertContains(r, "2 de 7")

    def test_tela_do_usuario_mostra_tarefas_e_nao_permissoes_tecnicas(self):
        r = cliente(self.admin).get(f"/admin/auth/user/{self.funcionario.pk}/change/")
        self.assertEqual(r.status_code, 200)
        for t in TAREFAS:
            self.assertContains(r, t.titulo)
        self.assertNotContains(r, 'name="user_permissions"')
        self.assertNotContains(r, 'name="groups"')
        self.assertContains(r, 'value="movimentar"\n             id="id_tarefas_1" checked')

    def test_admin_libera_tarefa_e_salva(self):
        r = cliente(self.admin).post(f"/admin/auth/user/{self.funcionario.pk}/change/", {
            "username": "joao", "first_name": "João", "last_name": "", "is_active": "on",
            "perfil": FUNCIONARIO, "tarefas": ["estoque", "movimentar", "produtos"]})
        self.assertEqual(r.status_code, 302, r.content[:3000])
        joao = User.objects.get(pk=self.funcionario.pk)
        self.assertEqual(tarefas_do_usuario(joao), ["estoque", "movimentar", "produtos"])
        self.assertTrue(joao.has_perm("estoque.change_produto"))

    def test_admin_nao_bloqueia_a_propria_gestao(self):
        admin2 = criar_usuario("admin2", ADMINISTRADOR)
        r = cliente(admin2).post(f"/admin/auth/user/{admin2.pk}/change/", {
            "username": "admin2", "first_name": "", "last_name": "", "is_active": "on",
            "perfil": ADMINISTRADOR, "tarefas": ["estoque"]})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Você não pode bloquear a sua própria tarefa")

    def test_criar_usuario_pelo_admin(self):
        r = cliente(self.admin).post("/admin/auth/user/add/", {
            "username": "carla", "first_name": "Carla", "last_name": "",
            "password1": SENHA, "password2": SENHA, "perfil": GESTOR, "tarefas": ["estoque", "historico"]})
        self.assertEqual(r.status_code, 302, r.content[:3000])
        carla = User.objects.get(username="carla")
        self.assertEqual(perfil_do_usuario(carla), GESTOR)
        self.assertEqual(tarefas_do_usuario(carla), ["estoque", "historico"])

    def test_admin_comum_nao_edita_administrador_principal(self):
        root = User.objects.create_superuser("root", password=SENHA)
        admin2 = criar_usuario("admin2", ADMINISTRADOR)
        r = cliente(admin2).get(f"/admin/auth/user/{root.pk}/change/")
        self.assertNotContains(r, 'name="tarefas"', status_code=r.status_code)

    def test_grupos_nao_aparecem_no_admin(self):
        self.assertEqual(cliente(self.admin).get("/admin/auth/group/").status_code, 404)


# --------------------------------------------------------------------------
# Comandos de gerenciamento
# --------------------------------------------------------------------------
class ComandosTests(TestCase):
    def test_configurar_grupos_e_idempotente(self):
        Group.objects.get(name=GESTOR).delete()
        out = io.StringIO()
        call_command("configurar_grupos", stdout=out)
        call_command("configurar_grupos", stdout=out)
        self.assertEqual(Group.objects.filter(name=GESTOR).count(), 1)
        self.assertIn("criado", out.getvalue())
        self.assertIn("já existia", out.getvalue())

    def test_criar_administrador(self):
        with mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": SENHA}):
            call_command("criar_administrador", "--username", "chefe", "--nome", "Ana Lima",
                         "--no-input", stdout=io.StringIO())
        u = User.objects.get(username="chefe")
        self.assertTrue(u.is_superuser and u.is_staff)
        self.assertEqual((u.first_name, u.last_name), ("Ana", "Lima"))
        self.assertEqual(perfil_do_usuario(u), ADMINISTRADOR)
        with self.assertRaises(CommandError), mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": SENHA}):
            call_command("criar_administrador", "--username", "CHEFE", "--no-input")

    def test_criar_administrador_se_nao_existir_nao_troca_a_senha(self):
        with mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": SENHA}):
            call_command("criar_administrador", "--username", "chefe", "--no-input", stdout=io.StringIO())
        with mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": "outra-senha"}):
            out = io.StringIO()
            call_command("criar_administrador", "--username", "chefe", "--no-input",
                         "--se-nao-existir", stdout=out)
        self.assertIn("já existe", out.getvalue())
        self.assertTrue(cliente().login(username="chefe", password=SENHA))

    def test_backup_banco(self):
        from django.db import connection
        if connection.vendor != "sqlite":
            with self.assertRaises(CommandError):
                call_command("backup_banco", stdout=io.StringIO())
            return
        import tempfile
        with tempfile.TemporaryDirectory() as pasta:
            antigo = Path(pasta) / "realbox_20000101_000000.sqlite3"
            antigo.write_bytes(b"")
            os.utime(antigo, (0, 0))
            out = io.StringIO()
            call_command("backup_banco", "--pasta", pasta, "--dias", "30", stdout=out)
            self.assertIn("Backup criado", out.getvalue())
            self.assertFalse(antigo.exists())
            self.assertEqual(len(list(Path(pasta).glob("realbox_*.sqlite3"))), 1)

    def test_criar_administrador_aceita_senha_simples_por_padrao(self):
        with mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": "123"}):
            call_command("criar_administrador", "--username", "simples", "--no-input", stdout=io.StringIO())
        self.assertTrue(cliente().login(username="simples", password="123"))

    @override_settings(AUTH_PASSWORD_VALIDATORS=[
        {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
        {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    ])
    def test_criar_administrador_recusa_senha_fraca_com_senha_forte_ligada(self):
        with self.assertRaises(CommandError), mock.patch.dict(os.environ, {"REALBOX_ADMIN_PASSWORD": "123"}):
            call_command("criar_administrador", "--username", "fraco", "--no-input")
        self.assertFalse(User.objects.filter(username="fraco").exists())

    @override_settings(DEBUG=True)
    def test_popular_demo(self):
        with mock.patch.dict(os.environ, {"REALBOX_DEMO_PASSWORD": SENHA}):
            call_command("popular_demo", "--usuarios", stdout=io.StringIO())
        self.assertGreater(Produto.objects.count(), 10)
        self.assertEqual(perfil_do_usuario(User.objects.get(username="joao")), FUNCIONARIO)
        # todo saldo deve bater com a soma das movimentações
        for p in Produto.objects.all():
            soma = sum(m.quantidade_com_sinal for m in p.movimentacoes.all())
            self.assertEqual(p.saldo_atual, soma, p.codigo)
        with self.assertRaises(CommandError):  # não roda em banco com produtos
            call_command("popular_demo")

    @override_settings(DEBUG=False)
    def test_popular_demo_bloqueado_em_producao(self):
        with self.assertRaises(CommandError):
            call_command("popular_demo")
