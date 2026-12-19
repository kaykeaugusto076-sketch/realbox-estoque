from django.urls import path

from . import views

urlpatterns = [
    path("", views.PainelView.as_view(), name="painel"),
    path("movimentar/", views.MovimentarView.as_view(), name="movimentar"),
    path("historico/", views.HistoricoView.as_view(), name="historico"),

    # Produtos
    path("produtos/", views.ProdutoListView.as_view(), name="produto_lista"),
    path("produtos/novo/", views.ProdutoCreateView.as_view(), name="produto_novo"),
    path("produtos/<int:pk>/editar/", views.ProdutoUpdateView.as_view(), name="produto_editar"),
    path("produtos/<int:pk>/alternar-ativo/", views.produto_alternar, name="produto_alternar"),

    # Categorias
    path("categorias/", views.categoria_lista, name="categoria_lista"),
    path("categorias/nova/", views.categoria_novo, name="categoria_novo"),
    path("categorias/<int:pk>/editar/", views.categoria_editar, name="categoria_editar"),
    path("categorias/<int:pk>/alternar-ativo/", views.categoria_alternar, name="categoria_alternar"),

    # Setores
    path("setores/", views.setor_lista, name="setor_lista"),
    path("setores/novo/", views.setor_novo, name="setor_novo"),
    path("setores/<int:pk>/editar/", views.setor_editar, name="setor_editar"),
    path("setores/<int:pk>/alternar-ativo/", views.setor_alternar, name="setor_alternar"),

    # Usuários (Administrador)
    path("usuarios/", views.UsuarioListView.as_view(), name="usuario_lista"),
    path("usuarios/novo/", views.UsuarioCreateView.as_view(), name="usuario_novo"),
    path("usuarios/<int:pk>/editar/", views.UsuarioUpdateView.as_view(), name="usuario_editar"),
    path("usuarios/<int:pk>/senha/", views.UsuarioSenhaView.as_view(), name="usuario_senha"),
]
