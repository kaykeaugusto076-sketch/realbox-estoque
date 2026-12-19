"""
Regras de negócio que alteram o saldo do estoque.

Toda mudança de saldo passa por `registrar_movimentacao`, que:
1. Abre uma transação (transaction.atomic): ou grava tudo, ou nada.
2. Trava a linha do produto (SELECT ... FOR UPDATE). Se dois funcionários
   derem saída do mesmo item ao mesmo tempo, o segundo espera o primeiro
   terminar e então enxerga o saldo já atualizado. Assim o saldo nunca
   fica errado nem negativo.
3. Valida as regras (quantidade > 0, setor/pessoa na saída, saldo suficiente).
4. Grava a movimentação e o novo saldo.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from .formatacao import formatar_qtd
from .models import Movimentacao, Produto


@transaction.atomic
def registrar_movimentacao(
    *, produto, tipo, quantidade, usuario, setor=None, pessoa_retirou="", motivo="", observacao=""
):
    """
    Registra uma movimentação e atualiza o saldo do produto.

    `produto` pode ser a instância ou o id. Retorna a Movimentacao criada.
    Lança ValidationError (com mensagens amigáveis por campo) se algo for inválido.
    """
    produto_id = getattr(produto, "pk", produto)

    # Trava a linha do produto até o fim da transação.
    produto = Produto.objects.select_for_update().get(pk=produto_id)
    if not produto.ativo:
        raise ValidationError({"produto": "Este produto está inativo e não pode ser movimentado."})

    mov = Movimentacao(
        produto=produto,
        tipo=tipo,
        quantidade=Decimal(quantidade),
        setor=setor,
        usuario_operador=usuario,
        pessoa_retirou=(pessoa_retirou or "").strip(),
        motivo=(motivo or "").strip(),
        observacao=(observacao or "").strip(),
    )
    mov.full_clean()  # quantidade > 0, setor/pessoa na saída, motivo na devolução etc.

    if mov.tipo == Movimentacao.Tipo.SAIDA and mov.quantidade > produto.saldo_atual:
        raise ValidationError({
            "quantidade": (
                f"Saldo insuficiente. Disponível: {formatar_qtd(produto.saldo_atual)} "
                f"{produto.unidade_medida}; solicitado: {formatar_qtd(mov.quantidade)}."
            )
        })

    produto.saldo_atual += mov.quantidade_com_sinal
    produto.save(update_fields=["saldo_atual", "atualizado_em"])

    mov.saldo_apos = produto.saldo_atual
    mov.save()
    return mov
