# Expone el SVR temporalmente con un túnel HTTPS de Cloudflare (gratis, sin cuenta).
# Sirve para probar el flujo completo desde un celular, en cualquier red: cámara, GPS y enlaces.
#
# Uso (desde la raíz del proyecto):
#   powershell -ExecutionPolicy Bypass -File .\scripts\tunel.ps1
#
# 1. Abre el túnel y espera su dirección https://….trycloudflare.com
# 2. Inicia el servidor y el procesador de tareas con SITIO_URL apuntando a esa dirección,
#    así los enlaces que se envían por correo, WhatsApp o SMS abren en el celular.
# 3. Inicia Mailpit si no estaba corriendo, para ver los correos en http://localhost:8025
# Ctrl+C cierra todo lo que abrió el script. La dirección cambia cada vez.

$raiz = Split-Path $PSScriptRoot -Parent
$python = Join-Path $raiz ".venv\Scripts\python.exe"

$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) { $cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
if (-not (Test-Path $cloudflared)) {
    Write-Error "No se encontró cloudflared. Instálelo con: winget install --id Cloudflare.cloudflared"
    exit 1
}

$procesos = @()
$registro = Join-Path $env:TEMP "svr_tunel_$PID.log"
try {
    # 1. Túnel. cloudflared escribe su dirección en la salida de errores.
    $tunel = Start-Process -FilePath $cloudflared -PassThru -WindowStyle Hidden `
        -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000" `
        -RedirectStandardError $registro
    $procesos += $tunel
    Write-Host "Abriendo el túnel..."
    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep -Seconds 1
        if ($tunel.HasExited) { break }
        $linea = Select-String -Path $registro -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" `
            -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($linea) { $url = $linea.Matches[0].Value }
    }
    if (-not $url) {
        Write-Error "cloudflared no entregó una dirección en 60 segundos. Revise $registro"
        exit 1
    }

    # 2. Servidor y tareas con la dirección pública (las variables de entorno mandan sobre .env)
    $env:SVR_TUNEL = "1"
    $env:SITIO_URL = $url
    # --insecure: con DEBUG=False, runserver solo sirve los archivos estáticos con esta opción
    $procesos += Start-Process -FilePath $python -WorkingDirectory $raiz -PassThru -NoNewWindow `
        -ArgumentList "manage.py", "runserver", "127.0.0.1:8000", "--insecure", "--noreload"
    # Tareas que corren cada minuto (revisión de controles y monitor de disponibilidad, P-02)
    & $python (Join-Path $raiz "manage.py") programar_tareas | Out-Null
    # Procesador de tareas: importación CSV, comparación facial, controles diarios y envíos
    $procesos += Start-Process -FilePath $python -WorkingDirectory $raiz -PassThru -NoNewWindow `
        -ArgumentList "manage.py", "qcluster"

    # 3. Mailpit, solo si no estaba corriendo
    $mailpit = Join-Path $HOME "herramientas\mailpit\mailpit.exe"
    if ((Test-Path $mailpit) -and -not (Get-Process mailpit -ErrorAction SilentlyContinue)) {
        $procesos += Start-Process -FilePath $mailpit -PassThru -WindowStyle Hidden `
            -ArgumentList "--listen", "127.0.0.1:8025", "--smtp", "127.0.0.1:1025"
    }

    Write-Host ""
    Write-Host "  Sitio en el celular:  $url" -ForegroundColor Green
    Write-Host "  Sitio en este equipo: http://localhost:8000"
    Write-Host "  Correos (Mailpit):    http://localhost:8025"
    Write-Host ""
    Write-Host "  Mientras esté abierto, el sitio es accesible desde internet. Ctrl+C para cerrar."
    Write-Host ""
    Wait-Process -Id $tunel.Id
}
finally {
    # /T cierra también los procesos hijos (qcluster crea varios)
    foreach ($proceso in $procesos) {
        if ($proceso -and -not $proceso.HasExited) {
            taskkill /PID $proceso.Id /T /F 2>&1 | Out-Null
        }
    }
    Remove-Item Env:SVR_TUNEL, Env:SITIO_URL -ErrorAction SilentlyContinue
    Remove-Item $registro -ErrorAction SilentlyContinue
    Write-Host "Túnel, servidor, procesador de tareas y Mailpit (si lo abrió el script) detenidos."
}
