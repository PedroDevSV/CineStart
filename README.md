# 🎬 CineStart

[![CI](https://github.com/PedroDevSV/CineStart/actions/workflows/ci.yml/badge.svg)](https://github.com/PedroDevSV/CineStart/actions/workflows/ci.yml)

**CineStart** es un recomendador híbrido de películas pensado para **usuarios nuevos** (problema de arranque en frío). El usuario se registra con un alias, valora al menos 3 películas y recibe al instante 10 recomendaciones que se recalculan cada vez que valora o descarta una película. El motor combina similitud de contenido (géneros, temas, director, reparto, sinopsis), popularidad ponderada y reglas de diversidad. Un panel de administración mide cobertura, diversidad, novedad y aceptación.

Proyecto del módulo **C088 · Proyecto de Inteligencia Artificial y Big Data** (Curso de especialización en IA y Big Data), **Grupo 2**.

| Integrante | Rol | Responsabilidades |
|---|---|---|
| Ramón Moncholí | Data / BI | Ingesta, limpieza, EDA, cliente de TMDB, modelo de datos SQL/NoSQL |
| Roberto Raya | ML / BI | Features, clustering, motor de recomendación, reglas y validación |
| Pedro Sandoval | Platform / BI | API FastAPI, autenticación, Docker, CI y repositorio |
| Todos | Frontend | Web React (usuario y administración), KPIs y documentación |

> **Entrega final (NF4):** el commit evaluable es el del tag **`v1.0.0`** (ver [Versión de entrega](#-versión-de-entrega)). Cambios respecto a NF3 en [CHANGELOG.md](./CHANGELOG.md).

---

## 🚀 Arrancar desde cero

### Requisitos previos
- **Git** y **Docker Desktop** (Docker Compose v2.20+). Nada más: Python y Node se usan *dentro* de los contenedores.
- ~3 GB libres de disco y los puertos **8000** (API), **8080** (web), **5432** (Postgres) y **27017** (Mongo) libres.
- Opcional, solo para desarrollar fuera de Docker: Python 3.11 y Node 22.

### Pasos (modo local: no necesita cuentas externas)

```bash
git clone https://github.com/PedroDevSV/CineStart.git
cd CineStart
./arrancar.sh            # Windows (PowerShell): .\arrancar.ps1
```

En Windows también vale **doble clic en `CineStart.bat`**: lanza `arrancar.ps1` (sin tener que cambiar la política de PowerShell) y, cuando todo está en marcha, abre la web en el navegador. Acepta las mismas opciones (`CineStart.bat local -Demo`, `CineStart.bat parar`).

Ese único comando comprueba Docker, crea `environment/.env` con un `JWT_SECRET` aleatorio si no existe, construye las imágenes, levanta los cinco contenedores, siembra las bases y **espera a que la API esté sana** antes de dar las direcciones. La primera vez tarda unos minutos.

| Qué | URL |
|---|---|
| **Web** | http://localhost:8080 |
| API (documentación interactiva) | http://localhost:8000/docs |
| Salud de los servicios | http://localhost:8000/salud → `postgres ok`, `mongodb ok`, `4803` películas, versión del modelo |

| Comando | Qué hace |
|---|---|
| `./arrancar.sh` | Modo local (Postgres y Mongo en contenedores) |
| `./arrancar.sh local --demo` | Igual + administrador `admin` (contraseña `cinestart-admin`, o la de `ADMIN_PASSWORD`) + 40 usuarios simulados para que el panel tenga datos |
| `./arrancar.sh nube` | Web + API contra Neon y Atlas (necesita `environment/.env` con sus cadenas) |
| `./arrancar.sh parar` / `reset` | Parar / parar y borrar los datos locales |

En Linux/macOS hay además un `Makefile` con los mismos atajos (`make up`, `make demo`, `make logs`, `make estado`, `make admin ALIAS=…`, `make reentrenar …`; `make help` los lista). En PowerShell las opciones son `.\arrancar.ps1 local -Demo`, `.\arrancar.ps1 parar`…

**Orden de arranque** (lo gestiona Compose con healthchecks): `postgres` y `mongo` → `mongo-seed` (importa `movie_details`) → `api` (carga el catálogo y el motor) → `web`.

<details><summary>Sin el script (los mismos pasos a mano)</summary>

```bash
cp environment/.env.example environment/.env          # y pon un JWT_SECRET de 32+ caracteres:
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose -f environment/docker-compose.yml -f environment/docker-compose.local.yml up --build -d
```
Para parar: `... down` (con `-v` también se borran los datos).
</details>

### Crear un administrador

El panel `/admin` solo lo ve el rol `admin`:

```bash
docker compose -f environment/docker-compose.yml -f environment/docker-compose.local.yml \
  exec api python herramientas/crear_admin.py --alias tu_alias      # o: make admin ALIAS=tu_alias
```
Si el alias no existe lo crea (pide la contraseña sin mostrarla); si existe, lo convierte en admin. Cierra sesión y vuelve a entrar.

### Datos de uso simulados

Sin usuarios reales el panel saldría vacío. `herramientas/simular_uso.py` crea usuarios `sim_001`, `sim_002`… que se registran en los últimos 30 días, valoran el onboarding y vuelven varias veces: reciben recomendaciones **del motor real** y valoran o descartan según unos gustos aleatorios. No pueden iniciar sesión, `--borrar` los elimina y **se niega a escribir en Neon** salvo con `--permitir-nube`.

### Variables de entorno (`environment/.env`)

| Variable | Obligatoria | Para qué |
|---|---|---|
| `JWT_SECRET` | **Sí** | Firma de los tokens de sesión, **32 caracteres o más**. Sin ella la API no arranca (`arrancar.sh` la genera) |
| `TMDB_TOKEN` | No | «API Read Access Token» de [TMDB](https://www.themoviedb.org/settings/api). Sin él la API funciona, pero no completa pósters ni sinopsis en castellano ni busca fuera del catálogo |
| `CORS_ORIGINS` | No | Orígenes permitidos (por defecto la web de Docker, `http://localhost:8080`) |
| `LOG_LEVEL` | No | `INFO` por defecto. Los logs nunca llevan contraseñas, emails, tokens ni búsquedas |
| `LOGIN_MAX_FALLOS`, `LOGIN_BLOQUEO_MIN` | No | Límite de intentos de login: 5 fallos por alias bloquean 15 min (429) |
| `DATABASE_URL`, `MONGO_URI`, `MONGO_DB` | Solo en modo nube | El modo local las fija solo con el override `docker-compose.local.yml` |
| `PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGSSLMODE`, `PGCHANNELBINDING` | Solo en modo nube | Alternativa a `DATABASE_URL` para Neon |

`environment/.env` está en `.gitignore`: **nunca se sube**. Las claves reales se piden al equipo.

### Modo nube (Neon + MongoDB Atlas)

Usa las bases de datos reales del equipo en lugar de contenedores. Rellena en `environment/.env` las variables de Neon y Atlas (ver `environment/.env.example`) y arranca **solo** con el compose base:

```bash
./arrancar.sh nube        # o: docker compose -f environment/docker-compose.yml up --build -d
```
Atlas solo acepta IPs de su lista (*Network Access*). La API funciona aunque no haya `MONGO_URI` (sin emails de usuario y con el reparto pedido a TMDB).

---

## 🧪 Pruebas

| Qué | Cómo | Resultado |
|---|---|---|
| Lint | `ruff check src scripts` | sin errores |
| Build de la web | `cd src/web && npm ci && npm run build` | build correcto |
| Coherencia del motor (9 pruebas) | `cd src/models && python prueba_motor.py ../artefactos` | `TODO BIEN` |
| API completa (71 comprobaciones: auth, roles, límite de intentos, validaciones, onboarding, recomendaciones, biblioteca, admin, métricas, errores, `/salud`) | Postgres sembrado + `cd src/api && PRUEBA_PG="host=127.0.0.1 port=5432 user=cinestart password=cinestart dbname=cinestart" python prueba_api.py` (necesita `pip install -r requirements.txt mongomock`) | `TODO BIEN` |

Las pruebas de la API usan una copia local del esquema, **Mongo simulado (mongomock)** y **TMDB simulado**: no tocan servicios reales. Suponen la base recién sembrada (4.803 películas, sin otros usuarios).

La **CI** (GitHub Actions, `.github/workflows/ci.yml`) se ejecuta en cada PR, en cada push a `main` y en los tags `nf*` y `v*`: `Lint`, `Build de la web`, `Pruebas del motor`, `Pruebas de la API` (+ la herramienta de datos simulados) y **`Arranque con un comando`**, que ejecuta `./arrancar.sh local --demo` en una máquina limpia y comprueba `/salud`, la web y sus cabeceras de seguridad. Los logs se publican como artefactos de cada ejecución.

---

## 📈 Operación y MLOps

| Qué | Dónde |
|---|---|
| Salud real de las dependencias (503 si cae PostgreSQL) | `GET /salud` (también lo usa el healthcheck de Docker) |
| Métricas de la API: peticiones por ruta, p50/p95 en ms, errores 5xx con su id, tiempo activa | `GET /admin/metricas` (solo admin) |
| KPIs del recomendador: cobertura, diversidad, novedad, aceptación (y su evolución) | Panel `/admin` (`GET /admin/kpis`) |
| Logs: una línea por petición (método, ruta, estado, ms, id de petición); avisos si > 2 s o 5xx | `docker compose … logs -f api` / `make logs` |
| Versión del modelo y cómo se entrenó (fecha, parámetros, métricas, SHA-256 de cada artefacto) | `src/artefactos/modelo.json`; la versión sale en `/salud`, en cada respuesta de `/recomendaciones` y se guarda en cada lote servido |
| Reentrenar | `python scripts/reentrenar.py --csv tmdb_5000_clean.csv --version content-v1.1 [--aplicar]`: entrena en una carpeta temporal, pasa las pruebas del motor, compara con el modelo en uso y solo con `--aplicar` lo sustituye |

---

## 🏗️ Arquitectura

```
                    ┌──────────────────────── Docker Compose ───────────────────────────┐
 Navegador ──HTTP──▶│  web (nginx + React/Vite) :8080                                    │
                    │        │ REST/JSON + JWT                                           │
                    │        ▼                                                           │
                    │  api (FastAPI) :8000 ── motor híbrido (src/models) + artefactos    │
                    │     │          │               │                                  │
                    │     ▼          ▼               ▼                                  │
                    │ PostgreSQL   MongoDB        API de TMDB (HTTPS, solo lo que falta) │
                    │ (Neon o      (Atlas o      pósters, sinopsis es, búsquedas         │
                    │  contenedor) contenedor)                                           │
                    └────────────────────────────────────────────────────────────────────┘
```

- **PostgreSQL**: usuarios (alias + hash bcrypt), valoraciones, descartes, géneros, catálogo (`movies`), recomendaciones servidas (base de los KPIs) y «Mi lista».
- **MongoDB**: `movie_details` (reparto, equipo, keywords por película) y `user_contacts` (el email, dato personal, fuera de PostgreSQL).
- **Artefactos del motor** (`src/artefactos/`): embeddings, modelo TF-IDF/SVD/KMeans y vecinos, generados por `src/models/features.py` con **scikit-learn 1.7.2** y versionados en el repo.
- **Seguridad**: bcrypt (máx. 72 bytes), JWT con caducidad (7 días) y secreto de 32+ caracteres, roles `user`/`admin`, límite de intentos de login, validación de longitudes, alias único sin mayúsculas, secretos en `.env`, contenedores sin root y cabeceras de seguridad en nginx y en la API.
- **La API corre con un solo worker**: el catálogo y el motor viven en memoria.

---

## 📁 Estructura del repositorio

```
CineStart/
├── .github/workflows/ci.yml     CI: lint, build web, pruebas del motor y de la API, arranque completo con Docker
├── arrancar.sh · arrancar.ps1   arranque con un comando (Linux/macOS/Git Bash · Windows)
├── CineStart.bat                Windows: doble clic para arrancar y abrir la web
├── Makefile                     atajos: up, demo, logs, estado, admin, simular, pruebas, reentrenar
├── environment/                 Todo lo de Docker
│   ├── docker-compose.yml           modo nube: web + api
│   ├── docker-compose.local.yml     override local: postgres, mongo, mongo-seed
│   ├── api.Dockerfile · web.Dockerfile · nginx.conf
│   ├── .env.example                 plantilla de variables (sin secretos)
│   └── seed/
│       ├── postgres/                esquema + CSV del catálogo (genres, movies, movie_genre)
│       └── mongo/movie_details.json.gz    volcado de Mongo comprimido
├── src/
│   ├── api/                     API FastAPI (ver src/api/README.md)
│   │   ├── main.py · config.py · db.py · mongo.py · tmdb.py · catalogo.py · seguridad.py · monitor.py
│   │   ├── rutas/                   auth, peliculas, biblioteca, admin
│   │   ├── herramientas/            crear_admin.py, simular_uso.py
│   │   ├── sql/                     esquema local y migración de «Mi lista»
│   │   ├── prueba_api.py            71 comprobaciones
│   │   └── requirements.txt         dependencias de la API y del motor
│   ├── models/                  Motor: features.py (genera artefactos), motor.py, prueba_motor.py
│   ├── artefactos/              embeddings.npy, model.joblib, *.parquet y modelo.json (ficha del modelo)
│   └── web/                     React + Vite: usuario y /admin (ver src/web/README.md)
├── scripts/                     reentrenar.py y los análisis previos (analisis_kmeans.py, pruebas_merged.py)
├── data/                        tmdb_5000_movies.csv: CSV original del TMDB 5000 (Kaggle); el resto de CSV se ignora
├── docs/                        GUIA_USUARIO.md, DESPLIEGUE.md, Fase 1 (presentación de diseño) y muestras CSV de Neon
├── SPEC.md                      especificación técnica detallada (arquitectura, datos, API, Docker, CI)
├── CHANGELOG.md                 cambios de cada entrega (NF3 → NF4)
├── ruff.toml · .gitignore · .dockerignore · .gitattributes
└── README.md
```

> **Documentación:** este README (cómo arrancar y operar), [guía de usuario](./docs/GUIA_USUARIO.md), [despliegue](./docs/DESPLIEGUE.md), [SPEC.md](./SPEC.md) (detalle técnico) y [CHANGELOG.md](./CHANGELOG.md), más el README de cada módulo ([api](./src/api/README.md), [web](./src/web/README.md), [models](./src/models/README.md)).

---

## 🗂️ Datos, artefactos y licencias

| Dato | Origen | Dónde está | Licencia / privacidad |
|---|---|---|---|
| Catálogo (4.803 películas) | [TMDB 5000 Movie Dataset](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata) (Kaggle), limpiado | `environment/seed/postgres/*.csv` y `data/tmdb_5000_movies.csv` | Uso **no comercial con atribución a TMDB** |
| Detalle de películas (reparto, equipo…) | Mismo dataset | `environment/seed/mongo/movie_details.json.gz` (8 MB) | Ídem |
| Artefactos del motor | Generados con `src/models/features.py` | `src/artefactos/` (25 MB) | Derivados del dataset; no contienen datos personales |
| Pósters y sinopsis en castellano | API de TMDB, bajo demanda | Se guardan en la base de datos; las imágenes se sirven desde el CDN de TMDB | Atribución obligatoria (ver abajo) |
| Usuarios y valoraciones | Cuentas de prueba del equipo | Solo en las bases de datos | Sin datos de personas reales. En PostgreSQL solo alias y hash; el email va aparte, en Mongo |

El detalle de las tablas y colecciones está en [SPEC.md](./SPEC.md#4-modelo-de-datos).

### Desarrollo sin Docker (opcional)

API: `src/api/README.md` (necesita Python 3.11, un `src/api/.env` y Postgres/Mongo accesibles). Web: `cd src/web && npm install && npm run dev` (`VITE_USE_MOCKS=true` en `src/web/.env` la hace funcionar sola, con datos de ejemplo). Regenerar los artefactos del motor: `src/models/README.md`.

---

## 📌 Versión de entrega

| Entrega | Tag | Contenido |
|---|---|---|
| NF3 · producto funcional local | `nf3` | Web, API, motor, Docker y CI |
| **NF4 · versión final** | **`v1.0.0`** | Pulido, seguridad, automatización, monitorización y documentación final ([CHANGELOG](./CHANGELOG.md)) |

```bash
git clone https://github.com/PedroDevSV/CineStart.git && cd CineStart && git checkout v1.0.0 && ./arrancar.sh
```

---

## 🙏 Atribución

Este producto utiliza la API de TMDB pero no está avalado ni certificado por TMDB. Los datos de películas y las imágenes provienen de [The Movie Database (TMDB)](https://www.themoviedb.org/).

## 📄 Licencia

Proyecto académico, uso no comercial. Los datos están sujetos a los términos de TMDB y Kaggle.
