from decimal import Decimal


def formatar_qtd(valor):
    """
    Formata quantidades no padrão brasileiro, sem zeros inúteis:
    Decimal("20.000") -> "20" | Decimal("2.500") -> "2,5" | Decimal("1234.5") -> "1.234,5"
    """
    if valor is None:
        return ""
    valor = Decimal(valor)
    inteiro, _, frac = f"{valor:,.3f}".partition(".")
    inteiro = inteiro.replace(",", ".")
    frac = frac.rstrip("0")
    return f"{inteiro},{frac}" if frac else inteiro
