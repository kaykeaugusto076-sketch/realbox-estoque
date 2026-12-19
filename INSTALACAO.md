# Como colocar o Real Box para a equipe usar

O sistema roda em **um lugar só** e todos acessam esse mesmo lugar, então o saldo é o
mesmo para todo mundo, em tempo real. Há três formas; as duas primeiras são as mais simples.

| | A. Portátil (servidor da empresa) | B. Nuvem (Render) | C. Servidor com PostgreSQL |
|---|---|---|---|
| Instalar programas | **Nenhum** | **Nenhum** | Python + PostgreSQL |
| Como as pessoas acessam | Remote Desktop → atalho Real Box | Link na internet, de qualquer lugar | Remote Desktop → atalho Real Box |
| Custo | R$ 0 | Grátis para testar; ~US$ 14/mês para uso real | R$ 0 |
| Servidor ligado | Precisa | Não precisa | Precisa |
| Backup | Automático (pasta `backups`) | Automático (Render) | Automático (pg_dump) |

---

## A. Versão portátil (servidor da empresa, sem instalar nada)

Uma pasta com **tudo dentro**: o sistema, o Python e o banco de dados (SQLite).

### Gerar o pacote (no computador de desenvolvimento)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\gerar_portatil.ps1 -ComDados
```

Gera `dist\RealBox.zip` (~26 MB) já com os usuários, produtos e histórico atuais.
Sem `-ComDados`, o pacote vai vazio e o instalador pede a senha do `admin`.
**Com dados, o ZIP é confidencial:** não publique nem envie por canais abertos.

### Instalar no servidor

1. Copie o `RealBox.zip` para o servidor e **extraia em `C:\RealBox`**.
2. Dê **dois cliques em `Iniciar Real Box.bat`** e clique em **Sim** quando o Windows perguntar.
3. Pronto: o navegador abre o sistema. O atalho **Real Box** aparece na área de trabalho
   de todos que entram no servidor, e o sistema passa a ligar sozinho com o Windows.

**Dar acesso:** entre como `admin` → **Usuários → Novo usuário**, crie o login de cada
pessoa e ligue as tarefas dela. Cada pessoa entra no servidor pelo Remote Desktop e abre o atalho.

Backup, restauração e atualização estão explicados no `LEIA-ME.txt` dentro da pasta.

> Para 3 pessoas ao mesmo tempo no Remote Desktop, o servidor precisa dos Serviços de Área de
> Trabalho Remota (RDS) com licenças. Sem isso, o Windows Server aceita só 2 sessões.

---

## B. Nuvem (Render)

O sistema fica num servidor na internet: as pessoas abrem um link (ex.:
`https://realbox.onrender.com`) no computador, no Remote Desktop ou no celular.

### Publicar

1. Abra **https://render.com/deploy?repo=https://github.com/kaykeaugusto076-sketch/realbox-estoque**
   (ou, no Render: **New + → Blueprint** → escolha o repositório `realbox-estoque`).
2. Entre com a sua conta do **GitHub**.
3. O Render mostra o que vai criar (site `realbox` + banco `realbox-db`) e pede o valor de
   **`REALBOX_ADMIN_PASSWORD`**: é a senha do usuário `admin`. Use uma **senha forte**
   (8+ caracteres, não só números): na internet o sistema exige isso.
4. Clique em **Apply** e espere a publicação (~5 min). O link aparece no topo da página do serviço `realbox`.

O arquivo `render.yaml` usa o **plano gratuito** para testar: o site "dorme" após 15 min sem
uso (o primeiro acesso depois demora ~1 min) e o banco gratuito **expira em 30 dias**.
Para uso real, no painel do Render troque o site para **Starter** e o banco para **Basic**.

### Levar os dados atuais para a nuvem (opcional)

1. No Render, abra **realbox-db → Connect** e copie o **External Database URL**.
2. Neste computador, rode e cole o endereço quando pedir (ele não aparece na tela):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\enviar_para_nuvem.ps1
```

Os usuários, tarefas, produtos e histórico são copiados. O `admin` da nuvem passa a ter
a mesma senha do `admin` deste computador.

**Atualizações:** cada envio para o GitHub publica a versão nova sozinho.

---

## C. Servidor com PostgreSQL (avançado)

Mesma ideia da opção A, mas com PostgreSQL instalado no servidor (indicado para muitos
usuários ou se o TI preferir um banco de dados "de verdade").

Este guia coloca o Real Box em um **Windows Server** que as pessoas já acessam por
**Conexão de Área de Trabalho Remota (Remote Desktop)**. O sistema roda uma única vez
no servidor; cada pessoa entra no servidor e abre o atalho **Real Box**. Todos usam o
mesmo banco de dados, então o saldo é o mesmo para todo mundo, em tempo real.

```
 Pessoa 1 ─┐                     ┌───────────── Windows Server ─────────────┐
 Pessoa 2 ─┼── Remote Desktop ──▶│  navegador → http://localhost:8000        │
 Pessoa 3 ─┘                     │  Real Box (inicia com o Windows)          │
                                 │  PostgreSQL + backup diário às 23:00      │
                                 └──────────────────────────────────────────┘
```

Tempo estimado: **30 a 40 minutos**.

---

### Antes de começar

| Item | Detalhe |
|---|---|
| Servidor | Windows Server 2016 ou mais novo, 4 GB de RAM, 5 GB livres |
| Acesso | Usuário **administrador** do servidor |
| Várias pessoas ao mesmo tempo | O servidor precisa estar com os **Serviços de Área de Trabalho Remota (RDS)** e as licenças de acesso (CALs). Sem isso, o Windows Server aceita só 2 sessões de administração. Normalmente o TI da empresa já tem isso configurado. |
| Internet | Só durante a instalação (para baixar Python, PostgreSQL e o sistema) |

---

### Passo 1: levar os dados atuais (no computador antigo)

Se o sistema já está em uso em outro computador, gere um backup **nele**:

```powershell
cd C:\Users\kayke\Downloads\realbox
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
```

O arquivo fica em `backups\realbox_estoque_AAAAMMDD_HHMMSS.dump`. Copie para o
servidor (pendrive, pasta da rede, etc.), por exemplo em `C:\Temp\`.

> Se for começar do zero, pule este passo.

---

### Passo 2: instalar o Python (no servidor)

1. Baixe em **https://www.python.org/downloads/windows/** (versão 3.12 ou mais nova).
2. Na instalação, marque **"Add python.exe to PATH"**.
3. Clique em **Customize installation → Next** e marque **"Install Python for all users"**.
   (O sistema roda como serviço do Windows; com isso o Python fica disponível para ele.)
4. Conclua a instalação.

### Passo 3: instalar o PostgreSQL (no servidor)

1. Baixe em **https://www.enterprisedb.com/downloads/postgres-postgresql-downloads**
   (versão 18 para Windows x86-64).
2. Na instalação, aceite as opções padrão (porta **5432**).
3. Quando pedir a senha do usuário **postgres**, crie uma e **anote em lugar seguro**:
   o instalador do Real Box vai pedir essa senha uma vez.
4. No final, **desmarque** o "Stack Builder" (não é necessário).

### Passo 4: baixar o Real Box (no servidor)

1. Acesse **https://github.com/kaykeaugusto076-sketch/realbox-estoque**
2. Clique em **Code → Download ZIP**.
3. Extraia o ZIP. Dentro dele há a pasta `realbox-estoque-main`: mova-a para `C:\` e renomeie para
   **`C:\RealBox`**. Ela deve conter `manage.py`, `scripts`, etc.

> Quem usa Git pode fazer: `git clone https://github.com/kaykeaugusto076-sketch/realbox-estoque.git C:\RealBox`

### Passo 5: rodar o instalador (no servidor)

Abra o **PowerShell como Administrador** (botão direito no menu Iniciar → *Terminal (Administrador)*) e rode:

**Com os dados do computador antigo** (troque o nome do arquivo):

```powershell
cd C:\RealBox
powershell -ExecutionPolicy Bypass -File scripts\instalar_servidor.ps1 -Backup C:\Temp\realbox_estoque_20261219_230000.dump
```

**Começando do zero:**

```powershell
cd C:\RealBox
powershell -ExecutionPolicy Bypass -File scripts\instalar_servidor.ps1
```

O instalador:

1. cria o ambiente Python e instala as dependências;
2. cria o arquivo `.env` com uma chave secreta e uma senha do banco geradas na hora;
3. pede a **senha do postgres** (passo 3) e cria o banco `realbox_estoque`;
4. restaura o backup, se você informou um;
5. prepara o banco e os arquivos do sistema;
6. se o banco estiver vazio, pede para você **criar a senha do usuário `admin`**
   (ao digitar a senha, nada aparece na tela; é normal);
7. faz o sistema **iniciar sozinho com o Windows** e agenda o **backup diário às 23:00**;
8. cria o atalho **Real Box** na área de trabalho de **todos os usuários** do servidor.

No final aparece **"Pronto!"**. Se algo der errado, a mensagem em vermelho diz o motivo;
corrija e rode o mesmo comando de novo (o que já foi feito é mantido).

### Passo 6: usar

1. Cada pessoa entra no servidor pelo **Remote Desktop** com o próprio usuário do Windows.
2. Abre o atalho **Real Box** na área de trabalho (ou digita `http://localhost:8000` no navegador).
3. Faz login com o usuário do Real Box.

O primeiro acesso é com **`admin`**. Em **Usuários → Novo usuário**, crie um login para cada
pessoa e ligue as tarefas que ela pode fazer.

> Depois que o servidor estiver funcionando, **pare de usar o sistema no computador antigo**,
> para ninguém lançar movimentações no lugar errado.

---

### Dia a dia

| O que | Como |
|---|---|
| Backup | Automático, todo dia às 23:00, em `C:\RealBox\backups` (guarda 30 dias). Copie de vez em quando para outro lugar (pendrive, nuvem). |
| Backup na hora | `powershell -ExecutionPolicy Bypass -File scripts\backup.ps1` |
| Restaurar um backup | `powershell -ExecutionPolicy Bypass -File scripts\restaurar_backup.ps1 -Arquivo backups\ARQUIVO.dump` (pare o sistema antes) |
| Parar / iniciar o sistema | `Stop-ScheduledTask -TaskName "RealBox - Servidor"` / `Start-ScheduledTask -TaskName "RealBox - Servidor"` |
| Ver erros | `C:\RealBox\logs\realbox.log` |

#### Atualizar para uma versão nova

1. Faça um backup (`scripts\backup.ps1`).
2. Pare o sistema: `Stop-ScheduledTask -TaskName "RealBox - Servidor"`
3. Baixe o ZIP novo do GitHub e extraia **por cima** de `C:\RealBox`
   (o `.env`, os backups e os logs não estão no ZIP, então são mantidos).
   Com Git: `cd C:\RealBox; git pull`
4. Rode `C:\RealBox\.venv\Scripts\python.exe -m pip install -r C:\RealBox\requirements.txt`
5. Inicie: `Start-ScheduledTask -TaskName "RealBox - Servidor"` (as atualizações do banco são aplicadas sozinhas).

---

### Problemas comuns

| Sintoma | Solução |
|---|---|
| "Python 3.12 ou mais novo não encontrado" | Reinstale o Python marcando *Add python.exe to PATH*, feche e abra o PowerShell. |
| "PostgreSQL não encontrado" | Instale o PostgreSQL (passo 3). |
| "Erro no PostgreSQL. Confira a senha do 'postgres'" | A senha digitada não é a do passo 3, ou o serviço `postgresql-x64-18` está parado (Serviços do Windows). |
| O atalho abre "Não é possível acessar esse site" | Rode `Start-ScheduledTask -TaskName "RealBox - Servidor"` e veja `logs\realbox.log`. |
| A segunda/terceira pessoa derruba a primeira no Remote Desktop | O servidor não tem RDS/licenças para várias sessões. Fale com o TI. |
| Esqueci a senha do `admin` | `cd C:\RealBox; .venv\Scripts\python.exe manage.py changepassword admin` |
