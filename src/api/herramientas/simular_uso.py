"""
Datos de uso simulados para que el panel de administración tenga algo que medir.

Crea usuarios «sim_001», «sim_002»… que se registran en los últimos días, eligen géneros, valoran
películas del onboarding y vuelven varias veces: en cada visita reciben 10 recomendaciones del motor
real (las mismas reglas que la web) y valoran o descartan algunas según sus gustos. Todo se escribe con
fechas pasadas, así que las gráficas de 7/30/90 días salen con datos.

Los usuarios simulados NO pueden iniciar sesión (su hash de contraseña no es válido).

    # dentro de Docker (modo local)
    docker compose -f environment/docker-compose.yml -f environment/docker-compose.local.yml \\
        exec api python herramientas/simular_uso.py --usuarios 40 --dias 30
    # borrar lo simulado
    ... exec api python herramientas/simular_uso.py --borrar

Por seguridad se niega a escribir en Neon salvo con --permitir-nube.
"""
import argparse
import os
import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # la carpeta api/

import config  # noqa: E402
import db  # noqa: E402

sys.path.insert(0, str(config.CARPETA_MODELS))
from motor import Motor  # noqa: E402

PREFIJO = "sim_"
HASH_IMPOSIBLE = "!simulado-sin-acceso"   # bcrypt no lo reconoce: nadie puede entrar con estos usuarios


def es_nube():
    destino = " ".join([config.DATABASE_URL, os.getenv("PGHOST", "")]).lower()
    return "neon.tech" in destino


def borrar_simulados():
    ids = [r["id"] for r in db.filas("SELECT id FROM users WHERE alias LIKE %s", (PREFIJO + "%",))]
    with db.transaccion() as c:
        for tabla in ("ratings", "dismissals", "recommendations", "user_genre", "user_list"):
            c.execute(f"DELETE FROM {tabla} WHERE user_id = ANY(%s)", (ids,))
        c.execute("DELETE FROM users WHERE id = ANY(%s)", (ids,))
    return len(ids)


def afinidad(motor, movie_id, favoritos, gusto):
    """0-1: cuánto le encaja una película a un usuario simulado (géneros favoritos + gusto propio + azar)."""
    generos = set(motor.generos[motor.fila[movie_id]])
    coincide = len(generos & favoritos) / max(1, len(favoritos))
    return 0.55 * coincide + 0.25 * gusto.get(motor.genero_principal[motor.fila[movie_id]], 0.3) + 0.2 * random.random()


def nota(a):
    return max(1, min(5, round(1 + 4 * a + random.gauss(0, 0.6))))


def simular(motor, n_usuarios, dias, semilla):
    random.seed(semilla)
    generos = sorted({g for gs in motor.generos for g in gs})
    ahora = db.ahora()
    creados = recomendaciones = valoraciones = descartes = 0
    existentes = {r["alias"] for r in db.filas("SELECT alias FROM users WHERE alias LIKE %s", (PREFIJO + "%",))}
    numero = len(existentes)
    for _ in range(n_usuarios):
        numero += 1
        alias = f"{PREFIJO}{numero:03d}"
        alta = ahora - timedelta(days=random.uniform(0, dias), hours=random.uniform(0, 12))
        favoritos = set(random.sample(generos, random.randint(0, 3)))
        gusto = {g: random.random() for g in generos}
        with db.transaccion() as c:
            uid = db.siguientes_ids(c, "users")[0]
            c.execute("INSERT INTO users (id, alias, password_hash, role, active, created_at) "
                      "VALUES (%s, %s, %s, 'user', true, %s)", (uid, alias, HASH_IMPOSIBLE, alta))
            for g in favoritos:
                c.execute("INSERT INTO user_genre (user_id, genre_id) VALUES (%s, %s)", (uid, g))
            creados += 1

            # onboarding: valora entre 3 y 6 de las 20 que le enseña el motor (algunos abandonan antes)
            vistas = {}
            if random.random() < 0.9:
                for mid in random.sample(motor.onboarding(list(favoritos), 20), random.randint(3, 6)):
                    vistas[mid] = nota(afinidad(motor, mid, favoritos, gusto))
                    c.execute("INSERT INTO ratings (user_id, movie_id, rating, source, created_at) VALUES (%s, %s, %s, "
                              "'onboarding', %s)", (uid, mid, vistas[mid], alta + timedelta(minutes=2)))
                    valoraciones += 1
            if len(vistas) < 3:
                continue

            # visitas: en cada una recibe 10 recomendaciones y reacciona a algunas
            descartadas = []
            momento = alta + timedelta(minutes=5)
            for visita in range(random.randint(1, 5)):
                if momento > ahora:
                    break
                recs = motor.recomendar(vistas, descartes=descartadas, generos_fav=list(favoritos), n=10)
                lote = f"sim-{uid}-{visita}"
                rids = db.siguientes_ids(c, "recommendations", len(recs))
                for rid, (pos, r) in zip(rids, enumerate(recs, 1)):
                    c.execute("INSERT INTO recommendations (id, user_id, movie_id, batch_id, position, score, generated_at) "
                              "VALUES (%s, %s, %s, %s, %s, %s, %s)", (rid, uid, r["id"], lote, pos, r["score"], momento))
                recomendaciones += len(recs)
                for r in random.sample(recs, random.randint(0, 4)):
                    cuando = min(ahora, momento + timedelta(minutes=random.uniform(1, 30)))
                    a = afinidad(motor, r["id"], favoritos, gusto)
                    if a > 0.45 or random.random() < 0.3:
                        vistas[r["id"]] = nota(a)
                        c.execute("INSERT INTO ratings (user_id, movie_id, rating, source, created_at) VALUES (%s, %s, %s, "
                                  "'manual', %s) ON CONFLICT DO NOTHING", (uid, r["id"], vistas[r["id"]], cuando))
                        valoraciones += 1
                    else:
                        descartadas.append(r["id"])
                        c.execute("INSERT INTO dismissals (user_id, movie_id, created_at) VALUES (%s, %s, %s) "
                                  "ON CONFLICT DO NOTHING", (uid, r["id"], cuando))
                        descartes += 1
                momento += timedelta(days=random.uniform(0.5, dias / 4))
    return creados, recomendaciones, valoraciones, descartes


def main():
    ap = argparse.ArgumentParser(description="Datos de uso simulados para el panel de administración")
    ap.add_argument("--usuarios", type=int, default=40)
    ap.add_argument("--dias", type=int, default=30, help="los registros se reparten en estos últimos días")
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--borrar", action="store_true", help="borra todos los usuarios sim_* y sus datos")
    ap.add_argument("--permitir-nube", action="store_true", help="permite escribir en Neon (no recomendado)")
    a = ap.parse_args()
    if es_nube() and not a.permitir_nube:
        raise SystemExit("La base de datos es Neon: no escribo datos simulados ahí sin --permitir-nube.")
    db.abrir()
    try:
        if a.borrar:
            print(f"Borrados {borrar_simulados()} usuarios simulados.")
            return
        motor = Motor(config.ARTEFACTOS)
        u, r, v, d = simular(motor, max(1, a.usuarios), max(1, a.dias), a.semilla)
        print(f"Simulados {u} usuarios · {r} recomendaciones servidas · {v} valoraciones · {d} descartes.")
        print("Abre /admin en la web (con un usuario admin) para ver los KPIs.")
    finally:
        db.cerrar()


if __name__ == "__main__":
    main()
