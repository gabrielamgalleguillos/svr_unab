# Expone el SVR temporalmente con un túnel HTTPS de Cloudflare (gratis, sin cuenta).
# Sirve para probar la cámara y el GPS desde un celular, en cualquier red.
#
# Uso (desde la raíz del proyecto):   .\scripts\tunel.ps1
# Busque en la salida la línea «https://....trycloudflare.com» y ábrala en el celular.
# Ctrl+C cierra el túnel y el servidor. La dirección cambia cada vez que se inicia.

$raiz = Split-Path $PSScriptRoot -Parent
$python = Join-Path $raiz ".venv\Scripts\python.exe"

$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) { $cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
if (-not (Test-Path $cloudflared)) {
    Write-Error "No se encontró cloudflared. Instálelo con: winget install --id Cloudflare.cloudflared"
    exit 1
}

# --insecure: con DEBUG=False, runserver solo sirve los archivos estáticos con esta opción
$env:SVR_TUNEL = "1"
$servidor = Start-Process -FilePath $python -WorkingDirectory $raiz -PassThru -NoNewWindow `
    -ArgumentList "manage.py", "runserver", "127.0.0.1:8000", "--insecure", "--noreload"

try {
    & $cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
}
finally {
    Stop-Process -Id $servidor.Id -Force -ErrorAction SilentlyContinue
    Remove-Item Env:SVR_TUNEL
    Write-Host "Túnel y servidor detenidos."
}
