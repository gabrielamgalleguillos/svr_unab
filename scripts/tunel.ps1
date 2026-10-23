# Expone el SVR temporalmente con un túnel HTTPS de Cloudflare (gratis, sin cuenta).
# Sirve para probar la cámara y el GPS desde un celular, en cualquier red.
#
# Uso (desde la raíz del proyecto):
#   powershell -ExecutionPolicy Bypass -File .\scripts\tunel.ps1
# Busque en la salida la línea «https://....trycloudflare.com» y ábrala en el celular.
# Ctrl+C cierra el túnel, el servidor y el procesador de tareas. La dirección cambia cada vez.

$raiz = Split-Path $PSScriptRoot -Parent
$python = Join-Path $raiz ".venv\Scripts\python.exe"

$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) { $cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
if (-not (Test-Path $cloudflared)) {
    Write-Error "No se encontró cloudflared. Instálelo con: winget install --id Cloudflare.cloudflared"
    exit 1
}

$env:SVR_TUNEL = "1"
# --insecure: con DEBUG=False, runserver solo sirve los archivos estáticos con esta opción
$servidor = Start-Process -FilePath $python -WorkingDirectory $raiz -PassThru -NoNewWindow `
    -ArgumentList "manage.py", "runserver", "127.0.0.1:8000", "--insecure", "--noreload"
# Procesador de tareas en segundo plano (importación CSV, comparación facial, envíos)
$tareas = Start-Process -FilePath $python -WorkingDirectory $raiz -PassThru -NoNewWindow `
    -ArgumentList "manage.py", "qcluster"

try {
    & $cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
}
finally {
    # /T cierra también los procesos hijos (qcluster crea varios)
    foreach ($proceso in @($servidor, $tareas)) {
        taskkill /PID $proceso.Id /T /F 2>&1 | Out-Null
    }
    Remove-Item Env:SVR_TUNEL
    Write-Host "Túnel, servidor y procesador de tareas detenidos."
}
