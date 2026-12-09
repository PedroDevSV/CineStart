"""
Reentrenamiento del modelo con comprobaciones antes de sustituirlo.

    python scripts/reentrenar.py --csv tmdb_5000_clean.csv --version content-v1.1            # solo prueba
    python scripts/reentrenar.py --csv tmdb_5000_clean.csv --version content-v1.1 --aplicar  # y lo sustituye

1. Entrena con src/models/features.py en una carpeta temporal (no toca el modelo en uso).
2. Pasa las 9 pruebas de coherencia (src/models/prueba_motor.py) sobre el modelo nuevo.
3. Compara la ficha nueva (modelo.json) con la actual: películas, k, silueta, varianza, cola larga.
4. Solo con --aplicar y si todo ha ido bien, copia los artefactos a src/artefactos/.
   Después: reiniciar la API (docker compose restart api), commit y tag con la versión nueva.

Requisitos: pip install -r src/api/requirements.txt (misma versión de scikit-learn que la API).
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MODELS = RAIZ / "src" / "models"
ARTEFACTOS = RAIZ / "src" / "artefactos"
FICHEROS = ("movies_features.parquet", "neighbors_top50.parquet", "embeddings.npy", "model.joblib", "modelo.json")


def ficha(carpeta):
    f = Path(carpeta) / "modelo.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def main():
    ap = argparse.ArgumentParser(description="Reentrenar el modelo de CineStart con comprobaciones")
    ap.add_argument("--csv", required=True, help="CSV limpio (movies + credits unidos)")
    ap.add_argument("--version", required=True, help="versión nueva, p. ej. content-v1.1")
    ap.add_argument("--k", type=int, default=None, help="fijar el número de clusters")
    ap.add_argument("--aplicar", action="store_true", help="sustituir el modelo en uso si todo va bien")
    a = ap.parse_args()

    actual = ficha(ARTEFACTOS)
    if a.version == actual.get("version"):
        raise SystemExit(f"La versión {a.version} ya es la que está en uso: elige otra (p. ej. sube el número).")

    with tempfile.TemporaryDirectory(prefix="cinestart-modelo-") as tmp:
        print(f"1/3 Entrenando {a.version} en {tmp} …")
        orden = [sys.executable, str(MODELS / "features.py"), "--csv", a.csv, "--out", tmp, "--version", a.version]
        if a.k:
            orden += ["--k", str(a.k)]
        subprocess.run(orden, check=True)

        print("\n2/3 Pruebas de coherencia sobre el modelo nuevo …")
        pruebas = subprocess.run([sys.executable, "prueba_motor.py", tmp], cwd=MODELS)
        if pruebas.returncode != 0:
            raise SystemExit("Las pruebas fallan con el modelo nuevo: NO se sustituye el modelo en uso.")

        nueva = ficha(tmp)
        print("\n3/3 Comparación con el modelo en uso")
        filas = [("versión", actual.get("version"), nueva.get("version")),
                 ("películas", actual.get("datos", {}).get("peliculas"), nueva["datos"]["peliculas"])]
        for clave in ("silueta", "varianza_svd", "cola_larga", "C", "m"):
            filas.append((clave, actual.get("metricas", {}).get(clave), nueva["metricas"].get(clave)))
        filas.append(("k (clusters)", actual.get("parametros", {}).get("k"), nueva["parametros"]["k"]))
        print(f"   {'':<14}{'en uso':>16}{'nuevo':>16}")
        for nombre, antes, despues in filas:
            print(f"   {nombre:<14}{str(antes):>16}{str(despues):>16}")

        if not a.aplicar:
            print("\nTodo correcto. Para sustituir el modelo, repite con --aplicar.")
            return
        for f in FICHEROS:
            shutil.copy2(Path(tmp) / f, ARTEFACTOS / f)
        print(f"\nModelo {a.version} copiado a {ARTEFACTOS}.")
        print("Siguiente: docker compose ... restart api  ·  git add src/artefactos && "
              f"git commit -m 'Modelo {a.version}' && git tag modelo-{a.version}")


if __name__ == "__main__":
    main()
