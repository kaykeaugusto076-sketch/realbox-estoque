from .acesso import perfil_do_usuario


def perfil(request):
    """Disponibiliza {{ perfil_usuario }} em todos os templates (ex.: na navbar)."""
    user = getattr(request, "user", None)
    return {"perfil_usuario": perfil_do_usuario(user) if user else None}
