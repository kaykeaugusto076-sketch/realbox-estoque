# Real Box · Controle de Insumos

Sistema web para controlar o estoque de insumos da **Real Box**: entradas, saídas e devoluções, com saldo sempre correto, alertas de estoque baixo, histórico completo e controle de acesso por tarefa, ajustável pessoa a pessoa.

Feito com **Django 6 + PostgreSQL**, telas em **Bootstrap 5** (funcionam bem no celular) e pronto para rodar em produção no Windows ou no Linux.

![Python](https://img.shields.io/badge/Python-3.15-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-6.1-092E20?logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-4169E1?logo=postgresql&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-7952B3?logo=bootstrap&logoColor=white)
![Testes](https://img.shields.io/badge/testes-74%20passando-success)
![Cobertura](https://img.shields.io/badge/cobertura-95%25-success)

---

## Sumário

- [Funcionalidades](#funcionalidades)
- [Perfis e tarefas](#perfis-e-tarefas)
- [Regras de negócio](#regras-de-negócio)
- [Tecnologias](#tecnologias)
- [Instalação (desenvolvimento)](#instalação-desenvolvimento)
- [Dados de demonstração](#dados-de-demonstração)
- [Testes](#testes)
- [Produção no Windows](#produção-no-windows)
- [Produção no Linux](#produção-no-linux)
- [Backup e restauração](#backup-e-restauração)
- [Variáveis de ambiente](#variáveis-de-ambiente)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Decisões técnicas](#decisões-técnicas)

---

## Funcionalidades

| Tela | O que faz |
|---|---|
| **Painel** (`/`) | Cards com total de itens e quantos estão **OK**, em **Aviso** e **Urgentes** (clique para filtrar). Tabela com busca por código, descrição ou localização, filtros por categoria e status, badges coloridos e atalhos de Saída/Entrada em cada linha. |
| **Movimentar** (`/movimentar/`) | Registra **Entrada**, **Saída** ou **Devolução**, mostrando só os campos de cada tipo (entrada: sem setor nem pessoa; saída: setor e pessoa que retirou; devolução: setor e **motivo**). Mostra o saldo disponível ao escolher o produto, avisa antes de enviar se a saída passar do saldo, aceita vírgula (`2,5`) e alerta quando o item entra em Aviso/Urgente. |
| **Histórico** (`/historico/`) | Todas as movimentações com filtros por período, produto, setor e tipo, e **exportação para Excel (CSV)**. Mostra o saldo após cada lançamento. |
| **Produtos / Categorias / Setores** | Cadastros com ativar/inativar (nada é apagado). Produto novo pode ter **saldo inicial**, que entra no histórico como uma entrada. |
| **Usuários** (`/usuarios/`) | O Administrador cria acessos, escolhe o perfil, **liga ou desliga cada tarefa** da pessoa com um clique, desativa usuários e redefine senhas. |
| **Login** (`/login/`) | Todas as páginas exigem login; cada tela confere se a tarefa está liberada para o usuário. |

### Status do estoque

| Status | Regra | Cor |
|---|---|---|
| **Urgente** | saldo ≤ estoque mínimo | 🔴 vermelho |
| **Aviso** | saldo ≤ estoque de alerta | 🟠 laranja |
| **OK** | acima do alerta | 🟢 verde |

---

## Perfis e tarefas

O acesso é controlado por **tarefas**. Em **Usuários → Editar** (ou no Django Admin → Usuários), cada tarefa tem uma chave liga/desliga: o Administrador clica, liga ou desliga o que quiser e salva.

| Tarefa | Funcionário | Gestor | Administrador |
|---|:---:|:---:|:---:|
| Ver o painel de estoque | ✅ | ✅ | ✅ |
| Registrar entradas, saídas e devoluções | ✅ | ✅ | ✅ |
| Ver o histórico completo (sem ela, cada um vê só os próprios lançamentos) | | ✅ | ✅ |
| Cadastrar e editar produtos | | ✅ | ✅ |
| Cadastrar e editar categorias | | ✅ | ✅ |
| Cadastrar e editar setores | | ✅ | ✅ |
| Gerenciar usuários e acessos (inclui o Django Admin) | | | ✅ |

- O **perfil** (Funcionário, Gestor, Administrador) é o ponto de partida: ao escolher um perfil, as tarefas da tabela são marcadas. Depois cada pessoa pode ser ajustada à parte; a lista de usuários mostra "personalizado" quando alguém foge do padrão.
- Cada tarefa equivale a uma ou mais **permissões do Django**, gravadas no próprio usuário (`estoque/acesso.py`). Os grupos guardam só o nome do perfil.
- **Proteções:** ninguém bloqueia a própria tarefa de gerenciar usuários nem desativa a si mesmo; o superusuário (administrador principal) tem sempre acesso total e só ele altera outro superusuário.
- Quem não tem o painel liberado é levado para a primeira tela permitida.

---|:---:|:---:|:---:|
| Ver painel de estoque | ✅ | ✅ | ✅ |
| Registrar entrada / saída / devolução | ✅ | ✅ | ✅ |
| Histórico | só os próprios lançamentos | completo | completo |
| Cadastrar produtos, categorias e setores | | ✅ | ✅ |
| Criar usuários e definir perfis | | | ✅ |
| Django Admin | | | ✅ |

Os perfis são **Grupos do Django**, criados e sincronizados automaticamente a cada `migrate`. As telas checam **permissões** (não nomes de grupo), então o Administrador pode liberar uma permissão avulsa sem mudar o perfil de alguém.

---

## Regras de negócio

- **O saldo só muda por movimentação.** Toda alteração passa por uma única função (`estoque/services.py`), dentro de `transaction.atomic()` e com `select_for_update()`. Se duas pessoas derem saída do mesmo item ao mesmo tempo, a segunda espera a primeira e vê o saldo atualizado: **o saldo nunca fica negativo nem inconsistente**.
- **Saída maior que o saldo é bloqueada** com mensagem clara: *"Saldo insuficiente. Disponível: 3 UN; solicitado: 5."*
- **Na saída, setor e pessoa que retirou são obrigatórios.**
- **Na devolução, o motivo é obrigatório** (o setor é opcional). Na entrada, setor e pessoa não se aplicam e são descartados.
- **Quantidade sempre maior que zero**; frações permitidas (até 3 casas) para KG, L e M.
- **Estoque de alerta ≥ estoque mínimo.**
- **Nada é excluído** (soft delete): produtos, categorias e setores são inativados e o histórico fica preservado.
- **Proteção em duas camadas:** as regras críticas também são `CheckConstraint` no PostgreSQL, então nenhum caminho de código consegue gravar saldo negativo ou movimentação inválida.

---

## Tecnologias

- **Python 3.15 · Django 6.1** (templates, auth, grupos/permissões, `LoginRequiredMiddleware`)
- **PostgreSQL 18** com `psycopg 3`
- **Bootstrap 5.3** + Bootstrap Icons (via CDN)
- **python-decouple** para configuração via `.env`
- **WhiteNoise** para arquivos estáticos comprimidos e versionados
- **waitress** (Windows) / **gunicorn** (Linux) como servidor de aplicação
- **coverage** para medir a cobertura dos testes

---

## Instalação (desenvolvimento)

Pré-requisitos: **Python 3.12+**, **PostgreSQL 14+** e **Git**.

```powershell
# 1. Clonar e entrar na pasta
git clone <url-do-repositorio> realbox
cd realbox

# 2. Ambiente virtual e dependências
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

# 3. Configuração
copy .env.example .env                 # Linux/macOS: cp .env.example .env
#    edite o .env: SECRET_KEY e DB_PASSWORD
```

Gere uma `SECRET_KEY` com:

```powershell
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

Crie o usuário e o banco no PostgreSQL (no `psql` como `postgres`):

```sql
CREATE ROLE realbox WITH LOGIN PASSWORD 'a-mesma-senha-do-.env' CREATEDB;
CREATE DATABASE realbox_estoque OWNER realbox ENCODING 'UTF8' TEMPLATE template0;
```

> `CREATEDB` é necessário para o Django criar o banco temporário dos testes.

Crie as tabelas, o primeiro administrador e suba o servidor:

```powershell
python manage.py migrate
python manage.py criar_administrador --username admin --nome "Seu Nome"
python manage.py runserver
```

Acesse **http://127.0.0.1:8000** e entre com o administrador. Em **Usuários**, crie os acessos da equipe (ex.: *joao* como Funcionário, *renan* como Gestor).

---

## Dados de demonstração

Para apresentar o sistema ou treinar a equipe, use um **banco separado**:

```powershell
# no psql: CREATE DATABASE realbox_demo OWNER realbox;
$env:DB_NAME = "realbox_demo"
$env:REALBOX_DEMO_PASSWORD = "uma-senha-para-a-demo"
python manage.py migrate
python manage.py popular_demo --usuarios
python manage.py runserver
```

Cria 18 produtos em vários status, setores, categorias, dezenas de movimentações e os usuários `joao` (Funcionário), `renan` (Gestor) e `admin.demo` (Administrador), com a senha de `REALBOX_DEMO_PASSWORD` (variável de ambiente ou `.env`). O comando se recusa a rodar com `DEBUG=False` ou em um banco que já tenha produtos.

---

## Testes

```powershell
python manage.py test                       # 74 testes
python -m coverage run manage.py test       # com cobertura
python -m coverage report                   # ~95%
```

Os testes cobrem: soma e subtração do saldo, bloqueio de saldo negativo, cálculo do status (incluindo os limites exatos), constraints do banco, **duas saídas simultâneas** (threads com conexões reais), formulários, a **matriz de permissões** de todas as telas para cada perfil, a liberação e o bloqueio de tarefas (no sistema e no Django Admin), exportação CSV, proteção contra *open redirect*, páginas de erro e os comandos de gerenciamento.

---

## Produção no Windows

> **Servidor da empresa com Remote Desktop:** siga o guia passo a passo [INSTALACAO.md](INSTALACAO.md). O script `scripts\instalar_servidor.ps1` faz a instalação completa (banco, `.env`, administrador, início automático, backup diário e atalho para todos os usuários).

1. **Ajuste o `.env`**:
   ```ini
   DEBUG=False
   ALLOWED_HOSTS=192.168.0.10,estoque.realbox.local
   CSRF_TRUSTED_ORIGINS=http://192.168.0.10:8000,http://estoque.realbox.local:8000
   LOG_FILE=logs/realbox.log
   ```
2. **Teste a subida** (aplica migrations, roda `collectstatic`, `check --deploy` e inicia o waitress):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\iniciar_producao.ps1
   ```
3. **Inicie junto com o Windows** (PowerShell **como Administrador**):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\instalar_servico.ps1
   ```
4. **Libere a porta no Firewall** (como Administrador):
   ```powershell
   New-NetFirewallRule -DisplayName "RealBox 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private,Domain
   ```

Os outros computadores da rede acessam por `http://IP-DO-SERVIDOR:8000`.

> **HTTPS:** para acesso fora da rede interna, coloque um proxy com certificado na frente (IIS, Caddy ou Nginx) e ative `USE_HTTPS=True`, `BEHIND_PROXY=True` e, depois de validar, `SECURE_HSTS_SECONDS`.

---

## Produção no Linux

```bash
pip install -r requirements.txt
python manage.py migrate && python manage.py collectstatic --noinput
gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
```

Exemplo de serviço `systemd` (`/etc/systemd/system/realbox.service`):

```ini
[Unit]
Description=Real Box - Controle de Insumos
After=network.target postgresql.service

[Service]
User=realbox
WorkingDirectory=/opt/realbox
ExecStart=/opt/realbox/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
Restart=always

[Install]
WantedBy=multi-user.target
```

Coloque o Nginx na frente com HTTPS (ex.: Let's Encrypt) e use `USE_HTTPS=True` e `BEHIND_PROXY=True` no `.env`.

---

## Backup e restauração

**Backup manual** (gera `backups\realbox_estoque_AAAAMMDD_HHMMSS.dump`, valida o arquivo e apaga os com mais de 30 dias):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
```

**Backup diário automático** às 23h (PowerShell **como Administrador**; roda assim que o PC ligar se estiver desligado no horário):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\agendar_backup.ps1 -Horario 23:00
```

**Restaurar** (pare o servidor antes; pede para digitar `RESTAURAR`):

```powershell
# o backup mais recente, no banco do .env
powershell -ExecutionPolicy Bypass -File scripts\restaurar_backup.ps1

# testar um backup sem mexer no banco real
powershell -ExecutionPolicy Bypass -File scripts\restaurar_backup.ps1 -Banco realbox_teste_restauracao
```

No Linux, use `scripts/backup.sh` com o cron: `0 23 * * * /opt/realbox/scripts/backup.sh`.

> **Boa prática:** copie a pasta `backups` para outro lugar (nuvem, HD externo ou outro computador). Backup guardado na mesma máquina não protege contra falha de disco. Teste uma restauração de vez em quando.

O resultado de cada backup fica em `backups\backup.log`. A senha do banco é lida do `.env` e nunca aparece na tela nem no log.

---

## Variáveis de ambiente

Todas estão documentadas no [`.env.example`](.env.example). As principais:

| Variável | Descrição |
|---|---|
| `SECRET_KEY` | Chave secreta do Django (obrigatória) |
| `DEBUG` | `True` em desenvolvimento, **`False` em produção** |
| `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` | IPs/domínios pelos quais o sistema é acessado |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Conexão com o PostgreSQL |
| `USE_HTTPS`, `BEHIND_PROXY`, `SECURE_HSTS_SECONDS` | Segurança quando houver HTTPS |
| `LOG_LEVEL`, `LOG_FILE` | Logs no console e (opcional) em arquivo com rotação |
| `SERVER_HOST`, `SERVER_PORT`, `SERVER_THREADS` | Servidor waitress (`servidor.py`) |
| `BACKUP_DIR`, `BACKUP_RETENCAO_DIAS`, `PG_BIN` | Backup |

O `.env` **nunca** vai para o Git (está no `.gitignore`).

---

## Estrutura do projeto

```
realbox/
├── config/                  # settings, urls, wsgi
├── estoque/
│   ├── models.py            # Setor, Categoria, Produto, Movimentacao (+ constraints)
│   ├── services.py          # registrar_movimentacao: transação + select_for_update
│   ├── acesso.py            # tarefas, perfis e permissões de cada usuário
│   ├── forms.py             # formulários com Bootstrap e validações
│   ├── views.py             # telas com checagem de permissão
│   ├── admin.py             # Django Admin (somente leitura para movimentações)
│   ├── admin_usuarios.py    # Django Admin → Usuários com tarefas liga/desliga
│   ├── tests.py             # 74 testes
│   ├── templatetags/        # filtros |qtd e badges de status
│   ├── management/commands/ # configurar_grupos, criar_administrador, popular_demo
│   └── templates/estoque/   # telas do sistema
├── templates/               # base, login, páginas de erro, componentes
├── static/css/app.css
├── scripts/                 # produção, serviço, backup e restauração
├── servidor.py              # servidor waitress (Windows)
├── requirements.txt / requirements-dev.txt
└── .env.example
```

---

## Decisões técnicas

- **Serviço único para o saldo:** views, cadastro com saldo inicial e dados de demonstração usam a mesma função. Não existe outro jeito de alterar o saldo.
- **Trava pessimista (`select_for_update`)** em vez de travas otimistas: em um almoxarifado, conflitos no mesmo item são comuns e esperar alguns milissegundos é melhor do que pedir para o usuário repetir o lançamento.
- **`saldo_apos` na movimentação:** cada lançamento guarda o saldo resultante, o que facilita auditoria e conferência.
- **`DecimalField`** em vez de inteiros, para suportar KG, L e M fracionados, com exibição no padrão brasileiro (`1.234,5`).
- **Negar por padrão:** `LoginRequiredMiddleware` protege todas as rotas; uma tela nova já nasce exigindo login.
- **Movimentações imutáveis:** não podem ser editadas nem excluídas, nem no Django Admin. Correções são feitas com um novo lançamento (ex.: devolução).
