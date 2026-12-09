"""Monitorización básica de la API, sin servicios externos.

Cada petición deja una línea de log (método, ruta, estado, milisegundos e id de petición) y se suma
a unos contadores en memoria que el admin consulta en GET /admin/metricas.
Las rutas se guardan como plantilla (/peliculas/{movie_id}) y sin parámetros: así no se registran
búsquedas ni ids de usuario.
"""
import threading
import time
from collections import Counter, defaultdict, deque

INICIO = time.time()
_cerrojo = threading.Lock()
_peticiones = Counter()                          # "GET /recomendaciones" -> n
_estados = Counter()                             # "2xx", "4xx", "5xx" -> n
_tiempos = defaultdict(lambda: deque(maxlen=500))  # ruta -> últimos 500 tiempos (ms)
_errores = deque(maxlen=20)                      # últimos errores 5xx (ruta, estado, id, hora)


def registrar(ruta: str, estado: int, ms: float, id_peticion: str):
    with _cerrojo:
        _peticiones[ruta] += 1
        _estados[f"{estado // 100}xx"] += 1
        _tiempos[ruta].append(ms)
        if estado >= 500:
            _errores.append({"ruta": ruta, "estado": estado, "id": id_peticion,
                             "hora": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


def _percentil(valores, p):
    v = sorted(valores)
    return round(v[min(len(v) - 1, int(p * len(v)))], 1) if v else None


def resumen():
    with _cerrojo:
        rutas = [{"ruta": r, "peticiones": n, "p50_ms": _percentil(_tiempos[r], 0.5),
                  "p95_ms": _percentil(_tiempos[r], 0.95)} for r, n in _peticiones.most_common()]
        return {
            "segundos_activa": int(time.time() - INICIO),
            "peticiones": sum(_peticiones.values()),
            "por_estado": dict(_estados),
            "rutas": rutas,
            "ultimos_errores": list(_errores),
        }


def vaciar():
    with _cerrojo:
        _peticiones.clear()
        _estados.clear()
        _tiempos.clear()
        _errores.clear()
