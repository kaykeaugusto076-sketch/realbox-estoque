"""
Modelos do controle de insumos da Real Box.

Regras importantes:
- Nada é apagado de verdade: cadastros são inativados (campo `ativo`).
- O saldo de um produto só muda através de uma Movimentação, registrada
  dentro de uma transação com bloqueio de linha (ver estoque/services.py, Etapa 4).
- O banco também garante as regras críticas (CheckConstraints), para que
  nenhum caminho de código consiga gravar dados inválidos.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Case, F, Q, Value, When

# Quantidades aceitam frações (KG, L, M), com até 3 casas decimais.
QTD_MAX_DIGITS = 12
QTD_DECIMAL_PLACES = 3
QTD_MINIMA = Decimal("0.001")


# --------------------------------------------------------------------------
# Base para cadastros com inativação (soft delete)
# --------------------------------------------------------------------------
class AtivosManager(models.Manager):
    """Atalho: Model.ativos.all() devolve só os registros ativos."""

    def get_queryset(self):
        return super().get_queryset().filter(ativo=True)


class CadastroBase(models.Model):
    ativo = models.BooleanField("ativo", default=True, db_index=True)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    objects = models.Manager()
    ativos = AtivosManager()

    class Meta:
        abstract = True

    def inativar(self):
        self.ativo = False
        self.save(update_fields=["ativo", "atualizado_em"])

    def ativar(self):
        self.ativo = True
        self.save(update_fields=["ativo", "atualizado_em"])

    def delete(self, *args, **kwargs):
        # Bloqueia exclusão física: o histórico de movimentações depende destes dados.
        raise ValidationError("Registros não são excluídos. Use a opção de inativar.")


class Setor(CadastroBase):
    nome = models.CharField("nome", max_length=100, unique=True)

    class Meta:
        verbose_name = "setor"
        verbose_name_plural = "setores"
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        self.nome = self.nome.strip()
        super().save(*args, **kwargs)


class Categoria(CadastroBase):
    nome = models.CharField("nome", max_length=100, unique=True)

    class Meta:
        verbose_name = "categoria"
        verbose_name_plural = "categorias"
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        self.nome = self.nome.strip()
        super().save(*args, **kwargs)


# --------------------------------------------------------------------------
# Produto
# --------------------------------------------------------------------------
class StatusEstoque(models.TextChoices):
    OK = "OK", "OK"
    AVISO = "AVISO", "Aviso"
    URGENTE = "URGENTE", "Urgente"


# Cor Bootstrap de cada status (usada nos badges dos templates).
STATUS_COR = {
    StatusEstoque.OK: "success",       # verde
    StatusEstoque.AVISO: "warning",    # laranja/amarelo
    StatusEstoque.URGENTE: "danger",   # vermelho
}


class ProdutoQuerySet(models.QuerySet):
    def com_status(self):
        """
        Anota `status` calculado no próprio banco, permitindo filtrar e contar
        por status no painel sem carregar todos os produtos em memória.
        Mesma regra de Produto.status_estoque.
        """
        return self.annotate(
            status=Case(
                When(saldo_atual__lte=F("estoque_minimo"), then=Value(StatusEstoque.URGENTE)),
                When(saldo_atual__lte=F("estoque_alerta"), then=Value(StatusEstoque.AVISO)),
                default=Value(StatusEstoque.OK),
                output_field=models.CharField(max_length=10),
            )
        )

    def ativos(self):
        return self.filter(ativo=True)


class Produto(CadastroBase):
    class Unidade(models.TextChoices):
        UN = "UN", "Unidade"
        CX = "CX", "Caixa"
        KG = "KG", "Quilograma"
        L = "L", "Litro"
        M = "M", "Metro"
        PC = "PC", "Peça"
        RL = "RL", "Rolo"

    codigo = models.CharField("código", max_length=30, unique=True)
    descricao = models.CharField("descrição", max_length=200)
    localizacao = models.CharField(
        "localização", max_length=20, blank=True,
        help_text="Endereço no almoxarifado. Ex.: 1A003",
    )
    unidade_medida = models.CharField(
        "unidade de medida", max_length=2, choices=Unidade.choices, default=Unidade.UN
    )
    categoria = models.ForeignKey(
        Categoria, on_delete=models.PROTECT, related_name="produtos", verbose_name="categoria"
    )
    # O saldo só é alterado por movimentações (nunca editado à mão).
    saldo_atual = models.DecimalField(
        "saldo atual", max_digits=QTD_MAX_DIGITS, decimal_places=QTD_DECIMAL_PLACES,
        default=Decimal("0"), validators=[MinValueValidator(Decimal("0"))],
    )
    estoque_minimo = models.DecimalField(
        "estoque mínimo", max_digits=QTD_MAX_DIGITS, decimal_places=QTD_DECIMAL_PLACES,
        default=Decimal("0"), validators=[MinValueValidator(Decimal("0"))],
        help_text="Saldo igual ou abaixo deste valor = URGENTE.",
    )
    estoque_alerta = models.DecimalField(
        "estoque de alerta", max_digits=QTD_MAX_DIGITS, decimal_places=QTD_DECIMAL_PLACES,
        default=Decimal("0"), validators=[MinValueValidator(Decimal("0"))],
        help_text="Saldo igual ou abaixo deste valor = AVISO. Deve ser ≥ estoque mínimo.",
    )

    objects = ProdutoQuerySet.as_manager()
    ativos = AtivosManager.from_queryset(ProdutoQuerySet)()

    class Meta:
        verbose_name = "produto"
        verbose_name_plural = "produtos"
        ordering = ["codigo"]
        default_manager_name = "objects"
        constraints = [
            models.CheckConstraint(
                condition=Q(saldo_atual__gte=0),
                name="produto_saldo_nao_negativo",
                violation_error_message="O saldo do produto não pode ficar negativo.",
            ),
            models.CheckConstraint(
                condition=Q(estoque_minimo__gte=0) & Q(estoque_alerta__gte=0),
                name="produto_limites_nao_negativos",
                violation_error_message="Estoque mínimo e de alerta não podem ser negativos.",
            ),
            models.CheckConstraint(
                condition=Q(estoque_alerta__gte=F("estoque_minimo")),
                name="produto_alerta_maior_igual_minimo",
                violation_error_message="O estoque de alerta deve ser maior ou igual ao estoque mínimo.",
            ),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descricao}"

    def clean(self):
        super().clean()
        if (
            self.estoque_alerta is not None
            and self.estoque_minimo is not None
            and self.estoque_alerta < self.estoque_minimo
        ):
            raise ValidationError(
                {"estoque_alerta": "O estoque de alerta deve ser maior ou igual ao estoque mínimo."}
            )

    def save(self, *args, **kwargs):
        # Padroniza código e localização em maiúsculas, sem espaços nas pontas.
        self.codigo = self.codigo.strip().upper()
        self.localizacao = (self.localizacao or "").strip().upper()
        super().save(*args, **kwargs)

    @property
    def status_estoque(self):
        """URGENTE se saldo ≤ mínimo; AVISO se saldo ≤ alerta; senão OK."""
        if self.saldo_atual <= self.estoque_minimo:
            return StatusEstoque.URGENTE
        if self.saldo_atual <= self.estoque_alerta:
            return StatusEstoque.AVISO
        return StatusEstoque.OK

    @property
    def status_cor(self):
        """Classe de cor Bootstrap do status (success / warning / danger)."""
        return STATUS_COR[self.status_estoque]


# --------------------------------------------------------------------------
# Movimentação
# --------------------------------------------------------------------------
class Movimentacao(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = "ENTRADA", "Entrada"
        SAIDA = "SAIDA", "Saída"
        DEVOLUCAO = "DEVOLUCAO", "Devolução"

    # Tipos que somam ao saldo; os demais subtraem.
    TIPOS_QUE_SOMAM = {Tipo.ENTRADA, Tipo.DEVOLUCAO}

    produto = models.ForeignKey(
        Produto, on_delete=models.PROTECT, related_name="movimentacoes", verbose_name="produto"
    )
    tipo = models.CharField("tipo", max_length=10, choices=Tipo.choices, db_index=True)
    quantidade = models.DecimalField(
        "quantidade", max_digits=QTD_MAX_DIGITS, decimal_places=QTD_DECIMAL_PLACES,
        validators=[MinValueValidator(QTD_MINIMA, message="A quantidade deve ser maior que zero.")],
    )
    setor = models.ForeignKey(
        Setor, on_delete=models.PROTECT, null=True, blank=True,
        related_name="movimentacoes", verbose_name="setor",
        help_text="Obrigatório na saída.",
    )
    usuario_operador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="movimentacoes", verbose_name="operador",
    )
    pessoa_retirou = models.CharField(
        "pessoa que retirou", max_length=120, blank=True, help_text="Obrigatório na saída."
    )
    motivo = models.CharField(
        "motivo", max_length=200, blank=True, help_text="Obrigatório na devolução."
    )
    data_hora = models.DateTimeField("data e hora", auto_now_add=True, db_index=True)
    observacao = models.TextField("observação", blank=True)
    # Fotografia do saldo após o lançamento: facilita auditoria no histórico.
    saldo_apos = models.DecimalField(
        "saldo após", max_digits=QTD_MAX_DIGITS, decimal_places=QTD_DECIMAL_PLACES,
        null=True, blank=True, editable=False,
    )

    class Meta:
        verbose_name = "movimentação"
        verbose_name_plural = "movimentações"
        ordering = ["-data_hora", "-id"]
        indexes = [models.Index(fields=["produto", "-data_hora"], name="mov_produto_data_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantidade__gt=0),
                name="mov_quantidade_positiva",
                violation_error_message="A quantidade deve ser maior que zero.",
            ),
            models.CheckConstraint(
                condition=~Q(tipo="SAIDA") | (Q(setor__isnull=False) & ~Q(pessoa_retirou="")),
                name="mov_saida_exige_setor_e_pessoa",
                violation_error_message="Na saída, informe o setor e a pessoa que retirou.",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} de {self.quantidade} - {self.produto.codigo}"

    def clean(self):
        super().clean()
        self.pessoa_retirou = (self.pessoa_retirou or "").strip()
        self.motivo = (self.motivo or "").strip()
        erros = {}
        if self.quantidade is not None and self.quantidade <= 0:
            erros["quantidade"] = "A quantidade deve ser maior que zero."
        if self.tipo == self.Tipo.SAIDA:
            if not self.setor_id:
                erros["setor"] = "Informe o setor que está retirando o material."
            if not self.pessoa_retirou:
                erros["pessoa_retirou"] = "Informe o nome de quem retirou o material."
        if self.tipo == self.Tipo.DEVOLUCAO and not self.motivo:
            erros["motivo"] = "Informe o motivo da devolução."
        if erros:
            raise ValidationError(erros)

    @property
    def soma_ao_saldo(self):
        return self.tipo in self.TIPOS_QUE_SOMAM

    @property
    def quantidade_com_sinal(self):
        """Quantidade positiva para entradas/devoluções e negativa para saídas."""
        return self.quantidade if self.soma_ao_saldo else -self.quantidade
