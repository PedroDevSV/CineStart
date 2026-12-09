#!/usr/bin/env bash
# CineStart · arranque con un solo comando (Linux, macOS o Git Bash en Windows).
#
#   ./arrancar.sh              modo local: Postgres y Mongo en contenedores, sin cuentas externas
#   ./arrancar.sh nube         modo nube: Neon + Atlas según environment/.env
#   ./arrancar.sh local --demo además crea el admin «admin» y 40 usuarios simulados para el panel
#   ./arrancar.sh parar        para los contenedores (los datos se conservan)
#   ./arrancar.sh reset        para y BORRA los datos locales (vuelve al estado inicial)
#
# En Windows con PowerShell: .\arrancar.ps1 (mismas opciones).
set -euo pipefail
cd "$(dirname "$0")"

MODO="${1:-local}"
DEMO="${2:-}"
ENV_FILE=environment/.env
BASE=(-f environment/docker-compose.yml)
LOCAL=(-f environment/docker-compose.yml -f environment/docker-compose.local.yml)

info()  { printf '\033[1;36m›\033[0m %s\n' "$*"; }
error() { printf '\033[1;31m✗\033[0m %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || error "No encuentro Docker. Instala Docker Desktop y vuelve a ejecutar."
docker info >/dev/null 2>&1 || error "Docker no está en marcha. Abre Docker Desktop y espera a que arranque."
docker compose version >/dev/null 2>&1 || error "Falta Docker Compose v2 (viene con Docker Desktop)."

case "$MODO" in
  local) FICHEROS=("${LOCAL[@]}") ;;
  nube)  FICHEROS=("${BASE[@]}") ;;
  parar) docker compose "${LOCAL[@]}" down; exit 0 ;;
  reset) docker compose "${LOCAL[@]}" down -v; info "Datos locales borrados."; exit 0 ;;
  *) error "Modo desconocido «$MODO». Usa: local | nube | parar | reset" ;;
esac

# 1. Variables de entorno: si no hay .env se crea a partir del ejemplo con un JWT_SECRET aleatorio
if [ ! -f "$ENV_FILE" ]; then
  [ "$MODO" = "nube" ] && error "El modo nube necesita $ENV_FILE con las cadenas de Neon y Atlas (pídelas al equipo)."
  cp environment/.env.example "$ENV_FILE"
  SECRETO=$(head -c 48 /dev/urandom | base64 | tr -d '\n/+=' | head -c 64)
  sed -i.bak "s|^JWT_SECRET=.*|JWT_SECRET=$SECRETO|" "$ENV_FILE" && rm -f "$ENV_FILE.bak"
  info "Creado $ENV_FILE con un JWT_SECRET aleatorio (TMDB_TOKEN es opcional: añádelo para tener pósters)."
fi
grep -Eq '^JWT_SECRET=.{32,}' "$ENV_FILE" || error "Pon en $ENV_FILE un JWT_SECRET de 32 caracteres o más."

# 2. Construir y levantar
info "Construyendo y levantando CineStart en modo $MODO (la primera vez tarda unos minutos)…"
docker compose "${FICHEROS[@]}" up --build -d

# 3. Esperar a que la API esté sana (carga 4.800 películas y el motor)
info "Esperando a la API…"
for _ in $(seq 1 90); do
  ESTADO=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose "${FICHEROS[@]}" ps -q api)" 2>/dev/null || echo "?")
  [ "$ESTADO" = "healthy" ] && break
  [ "$ESTADO" = "unhealthy" ] && { docker compose "${FICHEROS[@]}" logs --tail 40 api; error "La API no arranca (logs arriba)."; }
  sleep 2
done
[ "$ESTADO" = "healthy" ] || error "La API tarda demasiado. Mira: docker compose ${FICHEROS[*]} logs api"

# 4. Opcional: datos de demostración
if [ "$DEMO" = "--demo" ]; then
  [ "$MODO" = "nube" ] && error "--demo solo en modo local (no se simulan datos en Neon)."
  info "Creando el administrador «admin» y 40 usuarios simulados…"
  CLAVE_ADMIN="${ADMIN_PASSWORD:-cinestart-admin}"
  docker compose "${FICHEROS[@]}" exec -T -e ADMIN_PASSWORD="$CLAVE_ADMIN" api python herramientas/crear_admin.py --alias admin
  docker compose "${FICHEROS[@]}" exec -T api python herramientas/simular_uso.py --usuarios 40 --dias 30
  info "Admin de demostración: alias «admin», contraseña «$CLAVE_ADMIN» (solo para el entorno local)."
fi

echo
info "CineStart está en marcha:"
echo "    Web ............ http://localhost:8080"
echo "    API (docs) ..... http://localhost:8000/docs"
echo "    Salud .......... http://localhost:8000/salud"
echo "    Parar .......... ./arrancar.sh parar"
