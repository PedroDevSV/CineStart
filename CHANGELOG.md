# Cambios

Formato: qué cambió en cada entrega y por qué. Los números de pruebas son los de `prueba_api.py` y `prueba_motor.py`.

## v1.0.0 · NF4 (versión final) · diciembre 2026

### Seguridad
- **Límite de intentos de login:** 5 fallos seguidos con el mismo alias (o 20 desde la misma IP) bloquean 15 minutos → `429` con `Retry-After`. La web muestra «Vuelve a intentarlo en 15 min».
- **Contraseñas de 8 caracteres a 72 bytes.** bcrypt solo usa 72 bytes y la versión 5 lanza un error con más: antes eso era un `500`, ahora es un `422` con mensaje claro (y la web lo avisa antes de enviar).
- `JWT_SECRET` de **32 caracteres o más**; si no, la API no arranca (y `arrancar.sh` genera uno aleatorio).
- **Índice único `lower(alias)`** en PostgreSQL: dos registros simultáneos ya no pueden crear el mismo alias (`409`).
- Si MongoDB no guarda el email, el registro se deshace: no quedan cuentas a medias.
- Cabeceras de seguridad en la API (`X-Content-Type-Options`, `Referrer-Policy`) y en nginx (`X-Frame-Options`, `Permissions-Policy`, sin versión de servidor).
- Logs **sin datos personales**: ni alias, ni emails, ni tokens, ni búsquedas (se quita el log de acceso de uvicorn, que llevaba la URL completa).
- Dependencias con versión fijada (`==`) en `requirements.txt`.

### Validaciones y gestión de errores
- Longitudes máximas en registro, login y búsquedas (`422`); géneros favoritos 0–3 y existentes (antes se recortaban en silencio).
- Errores no controlados → `500` en JSON con **id de petición** (`X-Request-ID`) y sin trazas internas; quedan en las métricas.
- **`/salud` comprueba de verdad** PostgreSQL (`503` si cae) y MongoDB (ping), con versión del modelo y tiempo activa.
- Pool de PostgreSQL que comprueba la conexión antes de usarla (Neon cierra las inactivas) y cierre limpio de Mongo y TMDB al parar.
- Web: **ErrorBoundary** (si una pantalla falla, «Reintentar» en lugar de página en blanco; detecta también una versión nueva publicada), tiempo máximo de 20 s por petición y mensajes claros para `429`, `503` y `5xx`.

### Automatización
- **Arranque con un comando:** `./arrancar.sh` (Linux/macOS/Git Bash) y `.\arrancar.ps1` (Windows). Comprueba Docker, crea el `.env` con secreto aleatorio, construye, levanta, espera a `/salud` y da las direcciones. Modos `local`, `nube`, `parar`, `reset` y `--demo`.
- **`CineStart.bat`**: en Windows, doble clic para arrancar (llama a `arrancar.ps1`) y abrir la web en el navegador.
- `Makefile` con atajos (`up`, `demo`, `logs`, `estado`, `admin`, `simular`, `pruebas`, `lint`, `reentrenar`).
- `herramientas/crear_admin.py` (sustituye al `UPDATE` a mano) y `herramientas/simular_uso.py` (usuarios `sim_*` con uso simulado a partir del motor real, para que el panel tenga datos; no escribe en Neon salvo con `--permitir-nube`).
- CI: nuevo job **«Arranque con un comando»** que ejecuta `./arrancar.sh local --demo` en una máquina limpia y prueba `/salud`, la web y sus cabeceras; tags `v*`; `ruff` también sobre `scripts/`.
- Healthcheck también en el contenedor de la web; `index.html` sin caché para que una versión nueva se vea al momento.

### Monitorización y MLOps
- **`GET /admin/metricas`:** peticiones por ruta (plantilla, sin ids), p50/p95 en ms, respuestas por tipo, últimos errores 5xx con su id, tiempo activa y ficha del modelo.
- Una línea de log por petición (método, ruta, estado, ms, id); aviso si tarda más de 2 s o es un 5xx.
- **Ficha del modelo `src/artefactos/modelo.json`:** versión, fecha, datos de entrada, parámetros, métricas (silueta, varianza SVD, C, m, cola larga) y SHA-256 de cada artefacto. `features.py` la escribe en cada entrenamiento (`--version`) y la API la expone.
- **`scripts/reentrenar.py`:** entrena en una carpeta temporal, pasa las pruebas del motor, compara con el modelo en uso y solo con `--aplicar` lo sustituye. Comprobado: reentrenar da los mismos clusters y embeddings (diferencia máxima 5·10⁻¹⁰).

### Código y documentación
- Comentarios «# Esto…» en `src/models/` y README de `src/artefactos/`.
- README con arranque en un comando, operación y MLOps; `docs/GUIA_USUARIO.md`, `docs/DESPLIEGUE.md`; SPEC actualizada.
- Corregido: el README decía «recomendaciones explicadas» (la web no explica por qué recomienda, por decisión de diseño) y enlazaba un `TO-DO.md` que ya no existe.

### Pruebas
- `prueba_api.py`: de **53 a 71** comprobaciones (límite de intentos, 72 bytes, longitudes, géneros, índice único, métricas, error 500 controlado, `/salud` 503).

## nf3 · producto funcional local · noviembre 2026
- Web React (usuario y panel de administración), API FastAPI con Neon, Atlas y TMDB, motor híbrido de contenido + popularidad con reglas de diversidad.
- Docker Compose (modo nube y modo local sembrado), CI con lint, build, pruebas del motor (9) y de la API (53) y build de imágenes.
