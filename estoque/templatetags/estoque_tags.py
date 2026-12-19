from django import template
from django.utils.html import format_html

from estoque.formatacao import formatar_qtd
from estoque.models import STATUS_COR, Movimentacao, StatusEstoque

register = template.Library()

_ICONE_STATUS = {
    StatusEstoque.OK: "bi-check-circle-fill",
    StatusEstoque.AVISO: "bi-exclamation-triangle-fill",
    StatusEstoque.URGENTE: "bi-x-octagon-fill",
}
_TIPO = {
    Movimentacao.Tipo.ENTRADA: ("success", "bi-box-arrow-in-down"),
    Movimentacao.Tipo.SAIDA: ("danger", "bi-box-arrow-up"),
    Movimentacao.Tipo.DEVOLUCAO: ("info", "bi-arrow-counterclockwise"),
}


@register.filter
def qtd(valor):
    """{{ produto.saldo_atual|qtd }} -> 2,5 | 20 | 1.234,5"""
    return formatar_qtd(valor)


@register.simple_tag
def badge_status(status):
    """Badge colorido do status de estoque (OK verde, Aviso laranja, Urgente vermelho)."""
    status = StatusEstoque(status)
    return format_html(
        '<span class="badge rounded-pill status-{}"><i class="bi {}"></i> {}</span>',
        STATUS_COR[status], _ICONE_STATUS[status], status.label,
    )


@register.simple_tag
def badge_tipo(mov):
    cor, icone = _TIPO[mov.tipo]
    return format_html(
        '<span class="badge text-bg-{}"><i class="bi {}"></i> {}</span>', cor, icone, mov.get_tipo_display()
    )


@register.simple_tag(takes_context=True)
def menu_ativo(context, *prefixos):
    """Marca o item do menu como ativo quando a URL atual começa com um dos prefixos."""
    caminho = context["request"].path
    for p in prefixos:
        if (p == "/" and caminho == "/") or (p != "/" and caminho.startswith(p)):
            return "active"
    return ""
