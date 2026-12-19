from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from estoque.forms import LoginForm

urlpatterns = [
    path(
        "login/",
        auth_views.LoginView.as_view(authentication_form=LoginForm, redirect_authenticated_user=True),
        name="login",
    ),
    # Logout só por POST (padrão do Django, evita logout por link malicioso).
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
    path("", include("estoque.urls")),
]
