param(
    [int]$ProxyPort = 11435,
    [string]$NgrokDomain = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Load .env values (only if not already set in environment)
$EnvFile = Join-Path $Root ".env"
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $k, $v = $line -split "=", 2
            $k = $k.Trim()
            $v = $v.Trim()
            if (-not [Environment]::GetEnvironmentVariable($k, "Process")) {
                [Environment]::SetEnvironmentVariable($k, $v, "Process")
            }
        }
    }
}

$OllamaBase = "http://127.0.0.1:11434"
$LlmModel = if ($env:OLLAMA_LLM_MODEL) { $env:OLLAMA_LLM_MODEL } else { "llama3.2" }
$EmbedModel = if ($env:OLLAMA_EMBEDDING_MODEL) { $env:OLLAMA_EMBEDDING_MODEL } else { "nomic-embed-text" }
if (-not $NgrokDomain -and $env:NGROK_DOMAIN) {
    $NgrokDomain = $env:NGROK_DOMAIN
}

function Test-Ollama {
    try {
        Invoke-RestMethod -Uri "$OllamaBase/api/tags" -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

# 1. Start Ollama if it is not already running
$OllamaProc = $null
if (-not (Test-Ollama)) {
    Write-Host "Starting Ollama..." -ForegroundColor Cyan
    $OllamaProc = Start-Process -FilePath "ollama" -ArgumentList "serve" -PassThru -WindowStyle Minimized
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Ollama) { break }
    }
    if (-not (Test-Ollama)) {
        Write-Error "Ollama did not start at $OllamaBase. Start Ollama manually and re-run this script."
        exit 1
    }
}
Write-Host "Ollama is running at $OllamaBase" -ForegroundColor Green

# 2. Check required models
$tags = (Invoke-RestMethod -Uri "$OllamaBase/api/tags" -TimeoutSec 5).models | ForEach-Object { $_.name }
foreach ($m in @($LlmModel, $EmbedModel)) {
    $ok = $tags | Where-Object { $_ -eq $m -or ($m -notmatch ":" -and $_ -eq "${m}:latest") }
    if (-not $ok) {
        Write-Warning "Model '$m' is not pulled yet. Run: ollama pull $m"
    }
}

# 3. Pick Python executable (.venv preferred)
$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }

# 4. Start safe reverse proxy (blocks /api/pull, /api/delete, etc.)
$env:OLLAMA_UPSTREAM = $OllamaBase
$env:PROXY_HOST = "127.0.0.1"
$env:PROXY_PORT = "$ProxyPort"
if (-not $env:OLLAMA_API_KEY) {
    Write-Warning "OLLAMA_API_KEY is empty. Set it in .env AND on Railway to protect your local Ollama!"
}

$ProxyProc = Start-Process -FilePath $PythonExe -ArgumentList "`"$Root\scripts\ollama_proxy.py`"" -PassThru -NoNewWindow
Start-Sleep -Seconds 1

try {
    $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
    $ngrok = Get-Command ngrok -ErrorAction SilentlyContinue

    if ($NgrokDomain -and $ngrok) {
        $ngrokHost = $NgrokDomain.Trim() -replace '^https?://', '' -replace '/.*$', ''
        $ngrokUrl = "https://$ngrokHost"
        $ngrokHelp = (& ngrok http --help 2>&1) -join "`n"
        Write-Host "`nStarting ngrok static URL tunnel: $ngrokUrl" -ForegroundColor Cyan
        Write-Host "Set Railway OLLAMA_HOST=$ngrokUrl (only needed once!)" -ForegroundColor Yellow
        if ($ngrokHelp -match '--url\b') {
            & ngrok http $ProxyPort --url $ngrokUrl
        } else {
            & ngrok http "--domain=$ngrokHost" $ProxyPort
        }
    } elseif ($ngrok) {
        Write-Host "`nStarting ngrok tunnel to http://127.0.0.1:$ProxyPort ..." -ForegroundColor Cyan
        Write-Host "Copy the https://*.ngrok-free.app (or .dev) URL printed below into Railway variable OLLAMA_HOST." -ForegroundColor Yellow
        & ngrok http $ProxyPort
    } elseif ($cloudflared) {
        Write-Host "`nStarting Cloudflare Quick Tunnel to http://127.0.0.1:$ProxyPort ..." -ForegroundColor Cyan
        Write-Host "Copy the https://*.trycloudflare.com URL printed below into Railway variable OLLAMA_HOST." -ForegroundColor Yellow
        & cloudflared tunnel --url "http://127.0.0.1:$ProxyPort"
    } else {
        Write-Host "`nNo tunnel tool found. Safe Ollama proxy is running at http://127.0.0.1:$ProxyPort" -ForegroundColor Yellow
        Write-Host "Install one of these (one-time) and re-run this script:" -ForegroundColor White
        Write-Host "  Option 1 (no account, free): winget install Cloudflare.cloudflared" -ForegroundColor Cyan
        Write-Host "  Option 2 (fixed URL, free):  winget install Ngrok.Ngrok" -ForegroundColor Cyan
        Write-Host "`nPress Enter to stop the proxy..."
        Read-Host | Out-Null
    }
} finally {
    if ($ProxyProc -and -not $ProxyProc.HasExited) {
        Stop-Process -Id $ProxyProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($OllamaProc -and -not $OllamaProc.HasExited) {
        Stop-Process -Id $OllamaProc.Id -Force -ErrorAction SilentlyContinue
    }
}
