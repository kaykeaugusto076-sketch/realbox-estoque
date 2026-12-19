<#
.SYNOPSIS
    Gera a versão portátil do Real Box (dist\RealBox.zip): sistema + Python + banco SQLite.

.DESCRIPTION
    Roda NESTE computador (o de desenvolvimento). O resultado funciona em outro
    Windows 64 bits sem instalar nada: é só extrair e dar dois cliques em
    "Iniciar Real Box.bat".

      1. Copia o Python (o mesmo do .venv), sem as partes que o sistema não usa.
      2. Copia as bibliotecas necessárias (Django, WhiteNoise, Waitress...).
      3. Copia o código do sistema (arquivos do Git) para a pasta "app".
      4. Cria o banco SQLite. Com -ComDados, leva os dados do banco atual (.env).
      5. Testa o Python portátil (check) e compacta tudo em dist\RealBox.zip.

    O ZIP gerado com -ComDados contém os usuários (senhas criptografadas) e o
    estoque: trate-o como arquivo confidencial.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\gerar_portatil.ps1 -ComDados
#>
param([switch]$ComDados)
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz
$VenvPy = Join-Path $Raiz ".venv\Scripts\python.exe"
$Dist = Join-Path $Raiz "dist"
$Pacote = Join-Path $Dist "RealBox"

function Write-Etapa($Texto) { Write-Host "==> $Texto" -ForegroundColor Cyan }

# Python base do .venv (pyvenv.cfg -> home)
$home_ = (Get-Content (Join-Path $Raiz ".venv\pyvenv.cfg") | Where-Object { $_ -like "home*" }).Split("=", 2)[1].Trim()
$versao = & $VenvPy -c "import sys; print('%d%d' % sys.version_info[:2])"

if (Test-Path $Pacote) { Remove-Item $Pacote -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Pacote | Out-Null

# 1. Python ----------------------------------------------------------------
Write-Etapa "1/5 Python $versao (de $home_)"
$pyDest = Join-Path $Pacote "python"
New-Item -ItemType Directory -Path $pyDest | Out-Null
Get-ChildItem $home_ -File | Where-Object { $_.Extension -in ".exe", ".dll", ".txt" -and $_.Name -ne "NEWS.txt" } |
    Copy-Item -Destination $pyDest
Copy-Item (Join-Path $home_ "DLLs") $pyDest -Recurse
$foraDaLib = @("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__", "venv")
robocopy (Join-Path $home_ "Lib") (Join-Path $pyDest "Lib") /E /NFL /NDL /NJH /NJS /NP /XD @foraDaLib | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Falha ao copiar a biblioteca do Python (robocopy $LASTEXITCODE)." }
Get-ChildItem (Join-Path $pyDest "DLLs") -Filter "_tkinter*" | Remove-Item -Force

# ._pth: o Python portátil ignora o registro/variáveis do Windows e só usa estas pastas.
@"
DLLs
Lib
Lib\site-packages
..\app
"@ | Set-Content -Path (Join-Path $pyDest "python$versao._pth") -Encoding ASCII

# 2. Bibliotecas -------------------------------------------------------------
Write-Etapa "2/5 Bibliotecas"
$sp = Join-Path $Raiz ".venv\Lib\site-packages"
$spDest = Join-Path $pyDest "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $spDest | Out-Null
# Só o necessário para rodar com SQLite (sem psycopg, gunicorn, coverage, pip).
$pacotes = @("django", "asgiref", "sqlparse", "tzdata", "whitenoise", "waitress", "decouple.py", "python_decouple")
foreach ($item in Get-ChildItem $sp) {
    $nome = $item.Name.ToLower()
    if ($pacotes | Where-Object { $nome -eq $_ -or $nome.StartsWith("$_-") -or $nome.StartsWith("$($_)_") }) {
        Copy-Item $item.FullName $spDest -Recurse
    }
}
Get-ChildItem $spDest -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# 3. Código do sistema --------------------------------------------------------
Write-Etapa "3/5 Código do sistema"
$appDest = Join-Path $Pacote "app"
$arquivos = git ls-files --cached --others --exclude-standard
foreach ($rel in $arquivos) {
    if ($rel -like "scripts/portatil/*" -or $rel -like ".claude/*") { continue }
    $origem = Join-Path $Raiz $rel
    if (-not (Test-Path $origem -PathType Leaf)) { continue }
    $destino = Join-Path $appDest $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $destino) | Out-Null
    Copy-Item $origem $destino
}
Get-ChildItem (Join-Path $Raiz "scripts\portatil") | Copy-Item -Destination $Pacote
foreach ($pasta in "dados", "backups", "logs") { New-Item -ItemType Directory -Force -Path (Join-Path $Pacote $pasta) | Out-Null }

# 4. Banco SQLite ---------------------------------------------------------------
Write-Etapa "4/5 Banco de dados"
$PyPortatil = Join-Path $pyDest "python.exe"
$banco = Join-Path $Pacote "dados\realbox.sqlite3"
$json = Join-Path $env:TEMP "realbox_portatil_dados.json"
# Variáveis só para estes comandos (o .env definitivo é criado pelo instalador no servidor).
$env:SECRET_KEY = "gerar-portatil-temporaria"
try {
    if ($ComDados) {
        # Exporta do banco atual (PostgreSQL do .env) usando o Python de desenvolvimento.
        & $VenvPy manage.py dumpdata --natural-foreign --natural-primary `
            -e contenttypes -e auth.permission -e admin.logentry -e sessions -o $json -v 0
        if ($LASTEXITCODE -ne 0) { throw "Falha ao exportar os dados atuais." }
    }
    $env:DB_ENGINE = "sqlite"; $env:SQLITE_PATH = $banco; $env:DEBUG = "False"
    Push-Location $appDest
    try {
        & $PyPortatil manage.py migrate --noinput -v 0
        if ($LASTEXITCODE -ne 0) { throw "Falha no migrate com o Python portátil." }
        if ($ComDados) {
            & $PyPortatil manage.py loaddata $json -v 1
            if ($LASTEXITCODE -ne 0) { throw "Falha ao importar os dados no SQLite." }
        }
        & $PyPortatil manage.py collectstatic --noinput -v 0
        if ($LASTEXITCODE -ne 0) { throw "Falha no collectstatic." }
        & $PyPortatil manage.py check
        if ($LASTEXITCODE -ne 0) { throw "check falhou no Python portátil." }
    } finally { Pop-Location }
}
finally {
    foreach ($v in "SECRET_KEY", "DB_ENGINE", "SQLITE_PATH", "DEBUG") { Remove-Item "Env:\$v" -ErrorAction SilentlyContinue }
    Remove-Item $json -ErrorAction SilentlyContinue
}

# 5. ZIP --------------------------------------------------------------------------
Write-Etapa "5/5 Compactando"
$zip = Join-Path $Dist "RealBox.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $Pacote -DestinationPath $zip -CompressionLevel Optimal
$mb = (Get-Item $zip).Length / 1MB
Write-Host ("`nPronto: {0} ({1:N0} MB)" -f $zip, $mb) -ForegroundColor Green
if ($ComDados) { Write-Host "Contém os dados atuais: não publique este arquivo." -ForegroundColor Yellow }
