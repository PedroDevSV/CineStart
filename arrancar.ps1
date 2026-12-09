# CineStart · arranque con un solo comando (Windows PowerShell).
#
#   .\arrancar.ps1              modo local: Postgres y Mongo en contenedores, sin cuentas externas
#   .\arrancar.ps1 nube         modo nube: Neon + Atlas según environment\.env
#   .\arrancar.ps1 local -Demo  además crea el admin «admin» y 40 usuarios simulados para el panel
#   .\arrancar.ps1 parar        para los contenedores (los datos se conservan)
#   .\arrancar.ps1 reset        para y BORRA los datos locales
#
# Si PowerShell no deja ejecutar scripts:  powershell -ExecutionPolicy Bypass -File .\arrancar.ps1
# O doble clic en CineStart.bat, que hace eso mismo y abre la web al terminar.
param(
    [ValidateSet("local", "nube", "parar", "reset")][string]$Modo = "local",
    [switch]$Demo
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$EnvFile = "environment\.env"
$Base = @("-f", "environment\docker-compose.yml")
$Local = @("-f", "environment\docker-compose.yml", "-f", "environment\docker-compose.local.yml")

function Info($t)  { Write-Host "> $t" -ForegroundColor Cyan }
function Fallo($t) { Write-Host "x $t" -ForegroundColor Red; exit 1 }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fallo "No encuentro Docker. Instala Docker Desktop." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Fallo "Docker no está en marcha. Abre Docker Desktop y espera a que arranque." }

switch ($Modo) {
    "parar" { docker compose @Local down; exit 0 }
    "reset" { docker compose @Local down -v; Info "Datos locales borrados."; exit 0 }
    "nube"  { $Ficheros = $Base }
    default { $Ficheros = $Local }
}

# 1. Variables de entorno: si no hay .env se crea a partir del ejemplo con un JWT_SECRET aleatorio
if (-not (Test-Path $EnvFile)) {
    if ($Modo -eq "nube") { Fallo "El modo nube necesita $EnvFile con las cadenas de Neon y Atlas." }
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secreto = ([Convert]::ToBase64String($bytes) -replace '[/+=]', '')
    (Get-Content "environment\.env.example") -replace '^JWT_SECRET=.*', "JWT_SECRET=$secreto" |
        Set-Content -Encoding utf8 $EnvFile
    Info "Creado $EnvFile con un JWT_SECRET aleatorio (TMDB_TOKEN es opcional: añádelo para tener pósters)."
}
if (-not (Select-String -Path $EnvFile -Pattern '^JWT_SECRET=.{32,}' -Quiet)) {
    Fallo "Pon en $EnvFile un JWT_SECRET de 32 caracteres o más."
}

# 2. Construir y levantar
Info "Construyendo y levantando CineStart en modo $Modo (la primera vez tarda unos minutos)..."
docker compose @Ficheros up --build -d
if ($LASTEXITCODE -ne 0) { Fallo "docker compose up ha fallado." }

# 3. Esperar a que la API esté sana
Info "Esperando a la API..."
$estado = "?"
for ($i = 0; $i -lt 90; $i++) {
    $id = docker compose @Ficheros ps -q api
    $estado = docker inspect -f '{{.State.Health.Status}}' $id 2>$null
    if ($estado -eq "healthy") { break }
    if ($estado -eq "unhealthy") { docker compose @Ficheros logs --tail 40 api; Fallo "La API no arranca (logs arriba)." }
    Start-Sleep -Seconds 2
}
if ($estado -ne "healthy") { Fallo "La API tarda demasiado. Mira: docker compose logs api" }

# 4. Opcional: datos de demostración
if ($Demo) {
    if ($Modo -eq "nube") { Fallo "-Demo solo en modo local (no se simulan datos en Neon)." }
    $clave = if ($env:ADMIN_PASSWORD) { $env:ADMIN_PASSWORD } else { "cinestart-admin" }
    Info "Creando el administrador «admin» y 40 usuarios simulados..."
    docker compose @Ficheros exec -T -e ADMIN_PASSWORD=$clave api python herramientas/crear_admin.py --alias admin
    docker compose @Ficheros exec -T api python herramientas/simular_uso.py --usuarios 40 --dias 30
    Info "Admin de demostración: alias «admin», contraseña «$clave» (solo para el entorno local)."
}

Write-Host ""
Info "CineStart está en marcha:"
Write-Host "    Web ............ http://localhost:8080"
Write-Host "    API (docs) ..... http://localhost:8000/docs"
Write-Host "    Salud .......... http://localhost:8000/salud"
Write-Host "    Parar .......... .\arrancar.ps1 parar"
