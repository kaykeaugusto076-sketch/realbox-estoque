# Funções compartilhadas pelos scripts (carregado com: . "$PSScriptRoot\_comum.ps1")

$Raiz = Split-Path -Parent $PSScriptRoot

function Read-DotEnv {
    <# Lê o .env do projeto e devolve um hashtable (ignora comentários e linhas vazias). #>
    $arquivo = Join-Path $Raiz ".env"
    if (-not (Test-Path $arquivo)) { throw "Arquivo .env não encontrado em $Raiz" }
    $vars = @{}
    foreach ($linha in Get-Content $arquivo -Encoding UTF8) {
        $l = $linha.Trim()
        if ($l -eq "" -or $l.StartsWith("#") -or -not $l.Contains("=")) { continue }
        $chave, $valor = $l.Split("=", 2)
        $vars[$chave.Trim()] = $valor.Trim()
    }
    return $vars
}

function Get-Config($Env, $Chave, $Padrao) {
    if ($Env.ContainsKey($Chave) -and $Env[$Chave] -ne "") { return $Env[$Chave] }
    return $Padrao
}

function Get-PgTool($Env, $Nome) {
    <# Localiza pg_dump.exe / pg_restore.exe (PG_BIN no .env, PATH ou instalação padrão). #>
    $pasta = Get-Config $Env "PG_BIN" ""
    if ($pasta -and (Test-Path (Join-Path $pasta "$Nome.exe"))) { return (Join-Path $pasta "$Nome.exe") }
    $cmd = Get-Command $Nome -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $padrao = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\$Nome.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($padrao) { return $padrao.FullName }
    throw "$Nome.exe não encontrado. Defina PG_BIN no .env (ex.: C:\Program Files\PostgreSQL\18\bin)."
}

function Write-Log($Arquivo, $Mensagem, $Cor = "Gray") {
    $linha = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $Mensagem
    Write-Host $linha -ForegroundColor $Cor
    Add-Content -Path $Arquivo -Value $linha -Encoding UTF8
}
