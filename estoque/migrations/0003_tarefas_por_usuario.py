"""
Passa as permissões dos perfis (grupos) para cada usuário.

Antes, o acesso vinha do grupo (Funcionário/Gestor/Administrador). Agora cada
usuário guarda as próprias tarefas liberadas, e os grupos ficam só com o nome
do perfil (o esvaziamento é feito por acesso.sincronizar_grupos após o migrate).
Esta migração copia o que cada pessoa já tinha, para ninguém perder acesso.
"""

from django.db import migrations


def copiar_permissoes_dos_grupos(apps, schema_editor):
    User = apps.get_model("auth", "User")
    for user in User.objects.prefetch_related("groups__permissions"):
        perms = {p for g in user.groups.all() for p in g.permissions.all()}
        if perms:
            user.user_permissions.add(*perms)


class Migration(migrations.Migration):

    dependencies = [
        ("estoque", "0002_movimentacao_motivo"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(copiar_permissoes_dos_grupos, migrations.RunPython.noop),
    ]
