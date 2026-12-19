from django.shortcuts import render


def painel(request):
    """
    Painel inicial. Por enquanto só confirma o login e o perfil;
    os cards e a tabela de estoque entram na Etapa 5.
    (O login é exigido pelo LoginRequiredMiddleware.)
    """
    return render(request, "estoque/painel.html")
