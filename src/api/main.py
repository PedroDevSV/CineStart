"""
CineStart · API (FastAPI)

    cd api
    uvicorn main:app --reload        ->  http://localhost:8000/docs

Conecta la web con Neon (PostgreSQL), MongoDB Atlas, la API de TMDB y el motor de models/.
"""
import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import catalogo
import config
import db
import mongo
import monitor
import tmdb
from rutas import admin, auth, biblioteca, peliculas

logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # sin una línea por cada llamada a TMDB
log = logging.getLogger("cinestart")


@asynccontextmanager
async def arranque(app: FastAPI):
    db.abrir()
    log.info("PostgreSQL (Neon) conectado")
    try:
        mongo.abrir()
        if mongo.activo():
            log.info("MongoDB conectado")
    except Exception as e:  # sin Mongo la API sigue funcionando
        log.error("No se pudo conectar a MongoDB (%s): sigo sin él", e)
    tmdb.abrir()
    catalogo.cargar()
    parar = threading.Event()

    def recargar_cada_5_min():
        while not parar.wait(300):
            catalogo.recargar_todo()

    threading.Thread(target=recargar_cada_5_min, daemon=True).start()
    yield
    parar.set()
    tmdb.cerrar()
    mongo.cerrar()
    db.cerrar()
    log.info("API detenida (conexiones cerradas)")


app = FastAPI(title="CineStart API", version="1.0.0", lifespan=arranque)


@app.middleware("http")
async def medir(request: Request, call_next):
    """Id de petición, cabeceras de seguridad, una línea de log y las métricas de /admin/metricas."""
    id_peticion = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("Error no controlado en %s %s [id %s]", request.method, request.url.path, id_peticion)
        resp = JSONResponse(status_code=500, content={"detail": "Ha fallado algo en el servidor. Inténtalo de nuevo.",
                                                      "request_id": id_peticion})
    ms = (time.perf_counter() - t0) * 1000
    plantilla = getattr(request.scope.get("route"), "path", None) or "otra"
    ruta = f"{request.method} {plantilla}"
    if request.method != "OPTIONS":
        monitor.registrar(ruta, resp.status_code, ms, id_peticion)
        nivel = logging.WARNING if resp.status_code >= 500 or ms > 2000 else logging.INFO
        log.log(nivel, "%s %s %.0f ms [id %s]", ruta, resp.status_code, ms, id_peticion)
    resp.headers["X-Request-ID"] = id_peticion
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Request-ID", "Retry-After"])


@app.exception_handler(RequestValidationError)
async def datos_no_validos(request: Request, exc: RequestValidationError):
    # La web muestra `detail` tal cual: un texto en castellano mejor que la lista técnica de Pydantic
    campos = ", ".join(str(e["loc"][-1]) for e in exc.errors())
    return JSONResponse(status_code=422, content={"detail": f"Revisa estos datos: {campos}.", "errors": jsonable_encoder(exc.errors())})


@app.get("/salud")
def salud():
    """Comprueba de verdad cada dependencia. 503 si falla PostgreSQL (sin él la app no funciona);
    Mongo y TMDB son opcionales: si fallan se informa, pero la API sigue «sana»."""
    try:
        db.fila("SELECT 1")
        pg = "ok"
    except Exception as e:
        pg = f"error: {type(e).__name__}"
    estado = {
        "postgres": pg,
        "mongodb": mongo.comprobar(),
        "tmdb": "ok" if tmdb.activo() else "no configurado",
        "peliculas": len(catalogo.peliculas),
        "modelo": catalogo.MODEL_VERSION,
        "segundos_activa": int(time.time() - monitor.INICIO),
    }
    return JSONResponse(status_code=200 if pg == "ok" else 503, content=estado)


for r in (auth.router, peliculas.router, biblioteca.router, admin.router):
    app.include_router(r)
