"""
Popula o banco com dados de DEMONSTRAÇÃO (portfólio / treinamento).

    python manage.py popular_demo            # categorias, setores, produtos e movimentações
    python manage.py popular_demo --usuarios # + usuários joao (Funcionário), renan (Gestor)
                                             #   e admin.demo (Administrador)

A senha dos usuários de demonstração vem da variável REALBOX_DEMO_PASSWORD
(no ambiente ou no .env). Use somente em um banco de demonstração, nunca em produção:
por isso o comando se recusa a rodar com DEBUG=False (a menos que use --forcar).
"""

from decimal import Decimal as D

from decouple import config
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from estoque.acesso import ADMINISTRADOR, FUNCIONARIO, GESTOR, definir_perfil, sincronizar_grupos
from estoque.models import Categoria, Movimentacao, Produto, Setor
from estoque.services import registrar_movimentacao

CATEGORIAS = ["Embalagens", "Fitas e Adesivos", "EPI", "Limpeza", "Escritório", "Manutenção"]
SETORES = ["Expedição", "Produção", "Almoxarifado", "Administrativo", "Manutenção"]

# código, descrição, categoria, local, unidade, mínimo, alerta, entrada inicial, saídas
PRODUTOS = [
    ("CX-P01", "Caixa de papelão pequena 20x15x10", "Embalagens", "1A001", "UN", 100, 200, 850, [120, 80]),
    ("CX-M01", "Caixa de papelão média 40x30x25", "Embalagens", "1A002", "UN", 80, 150, 300, [90, 60, 20]),
    ("CX-G01", "Caixa de papelão grande 60x40x40", "Embalagens", "1A003", "UN", 50, 100, 120, [45, 30]),
    ("PLB-01", "Plástico bolha 1,30m", "Embalagens", "1B001", "RL", 3, 6, 12, [2, 3]),
    ("FIL-01", "Filme stretch 50cm", "Embalagens", "1B002", "RL", 5, 10, 8, [2]),
    ("FT-TR48", "Fita adesiva transparente 48mm", "Fitas e Adesivos", "2A001", "RL", 20, 40, 150, [24, 12]),
    ("FT-MK", "Fita crepe 24mm", "Fitas e Adesivos", "2A002", "RL", 10, 20, 25, [8]),
    ("ETQ-01", "Etiqueta térmica 100x150", "Fitas e Adesivos", "2A003", "RL", 10, 20, 9, [2]),
    ("LUV-NIT", "Luva nitrílica (par)", "EPI", "3A001", "PC", 50, 100, 400, [60, 40]),
    ("MSC-PFF2", "Máscara PFF2", "EPI", "3A002", "UN", 30, 60, 70, [25]),
    ("OCL-01", "Óculos de proteção incolor", "EPI", "3A003", "UN", 5, 10, 18, [3]),
    ("DET-5L", "Detergente neutro 5L", "Limpeza", "4A001", "L", 10, 20, D("47.5"), [D("7.5"), 5]),
    ("ALC-70", "Álcool 70% 1L", "Limpeza", "4A002", "L", 6, 12, 10, [D("2.5")]),
    ("PNO-01", "Pano multiuso", "Limpeza", "4A003", "PC", 20, 40, 100, [15]),
    ("PAP-A4", "Papel A4 resma 500 fls", "Escritório", "5A001", "CX", 2, 4, 6, [1]),
    ("CAN-AZ", "Caneta esferográfica azul", "Escritório", "5A002", "UN", 20, 40, 50, [12]),
    ("ABR-200", "Abraçadeira de nylon 200mm", "Manutenção", "6A001", "PC", 100, 200, 1000, [150]),
    ("FIO-2.5", "Fio flexível 2,5mm", "Manutenção", "6A002", "M", 20, 50, D("100"), [D("12.5"), D("30")]),
]


class Command(BaseCommand):
    help = "Popula o banco com dados de demonstração (não usar em produção)."

    def add_arguments(self, parser):
        parser.add_argument("--usuarios", action="store_true", help="Cria também joao, renan e admin.demo.")
        parser.add_argument("--forcar", action="store_true", help="Permite rodar com DEBUG=False.")

    @transaction.atomic
    def handle(self, *args, usuarios, forcar, **options):
        if not settings.DEBUG and not forcar:
            raise CommandError("DEBUG=False: este comando é só para demonstração. Use --forcar se tiver certeza.")
        if Produto.objects.exists():
            raise CommandError("O banco já tem produtos; a demonstração deve rodar em um banco vazio.")

        sincronizar_grupos()
        User = get_user_model()
        senha = config("REALBOX_DEMO_PASSWORD", default="")
        if usuarios and not senha:
            raise CommandError("Defina REALBOX_DEMO_PASSWORD (no ambiente ou no .env).")

        def criar_usuario(username, nome, sobrenome, perfil):
            u, _ = User.objects.get_or_create(username=username,
                                              defaults={"first_name": nome, "last_name": sobrenome})
            if senha:
                u.set_password(senha)
                u.save()
            definir_perfil(u, perfil)
            return u

        # Quem aparece como operador das movimentações de demonstração.
        if usuarios:
            joao = criar_usuario("joao", "João", "Silva", FUNCIONARIO)
            renan = criar_usuario("renan", "Renan", "Souza", GESTOR)
            criar_usuario("admin.demo", "Admin", "Demo", ADMINISTRADOR)
        else:
            joao = renan = User.objects.filter(is_superuser=True).first()
            if joao is None:
                raise CommandError("Crie um administrador antes (criar_administrador) ou use --usuarios.")

        cats = {n: Categoria.objects.get_or_create(nome=n)[0] for n in CATEGORIAS}
        setores = [Setor.objects.get_or_create(nome=n)[0] for n in SETORES]

        for i, (cod, desc, cat, local, un, minimo, alerta, entrada, saidas) in enumerate(PRODUTOS):
            p = Produto.objects.create(codigo=cod, descricao=desc, categoria=cats[cat], localizacao=local,
                                       unidade_medida=un, estoque_minimo=minimo, estoque_alerta=alerta)
            registrar_movimentacao(produto=p, tipo=Movimentacao.Tipo.ENTRADA, quantidade=entrada,
                                   usuario=renan, observacao="Saldo inicial (demonstração)")
            for j, qtd in enumerate(saidas):
                registrar_movimentacao(produto=p, tipo=Movimentacao.Tipo.SAIDA, quantidade=qtd,
                                       usuario=joao, setor=setores[(i + j) % len(setores)],
                                       pessoa_retirou=["Carlos", "Ana", "Bruno", "Paula"][(i + j) % 4])
        # Uma devolução para o histórico ter os três tipos.
        registrar_movimentacao(produto=Produto.objects.get(codigo="LUV-NIT"), tipo=Movimentacao.Tipo.DEVOLUCAO,
                               quantidade=10, usuario=joao, setor=setores[1],
                               observacao="Sobra devolvida pela produção")

        self.stdout.write(self.style.SUCCESS(
            f"Demonstração criada: {len(PRODUTOS)} produtos, {Movimentacao.objects.count()} movimentações"
            + (" e usuários joao / renan / admin.demo." if usuarios else ".")
        ))
