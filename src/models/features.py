"""
CineStart · Features y popularidad del recomendador de contenido.

Entrada : tmdb_5000_clean.csv (movies + credits ya unidos y limpios)
          o los dos CSV originales de Kaggle
Salida  : carpeta de artefactos con
    movies_features.parquet   una fila por película: id, título, soup, director, cast,
                              géneros, weighted_rating, wr_norm, long_tail, cluster_id
    neighbors_top50.parquet   (movie_id, neighbor_id, similarity, rank)
    embeddings.npy            matriz SVD normalizada (película x dimensiones), mismo orden que movies_features
    model.joblib              vectorizadores, SVD, KMeans y constantes C y m (para películas nuevas)

Uso:
    python features.py --csv tmdb_5000_clean.csv --out artefactos/
    python features.py --csv tmdb_5000_clean.csv --k 12      # fija el nº de clusters en vez de elegirlo por silueta
    python features.py --movies tmdb_5000_movies.csv --credits tmdb_5000_credits.csv   # con los originales
    python features.py --csv tmdb_5000_clean.csv --out artefactos/ --version content-v1.1   # versión del modelo

Además escribe modelo.json: la «ficha» del modelo (versión, fecha, datos de entrada, parámetros,
métricas del entrenamiento y huella SHA-256 de cada artefacto). La API la lee y la muestra en /salud.
"""
# Este archivo es el "entrenamiento" del modelo. Se ejecuta UNA vez (o cuando cambia el CSV):
# lee las películas, las convierte en números y guarda el resultado en la carpeta artefactos/.
# Después la API ya no vuelve a leer el CSV: solo carga esos artefactos.

import argparse                     # Esto lee las opciones de la línea de comandos (--csv, --out, --k)
import ast                          # Esto convierte texto con forma de lista de Python en una lista de verdad
import hashlib                      # Esto calcula la huella SHA-256 de cada artefacto
import json                         # Esto convierte texto JSON en listas y diccionarios
import re                           # Esto sirve para limpiar texto con expresiones regulares
from datetime import datetime, timezone   # Esto pone la fecha del entrenamiento en modelo.json
from pathlib import Path            # Esto maneja rutas de carpetas y archivos

import joblib                       # Esto guarda en disco objetos de Python (los modelos entrenados)
import numpy as np                  # Esto hace cálculos con matrices de números
import pandas as pd                 # Esto trabaja con tablas (leer el CSV, guardar parquet)
import sklearn                      # Esto da la versión de scikit-learn (se apunta en modelo.json)
from scipy.sparse import hstack     # Esto pega dos matrices una al lado de la otra
from sklearn.cluster import KMeans  # Esto agrupa las películas en familias (clusters)
from sklearn.decomposition import TruncatedSVD                 # Esto resume miles de columnas en 100
from sklearn.feature_extraction.text import TfidfVectorizer    # Esto convierte texto en números (TF-IDF)
from sklearn.metrics import silhouette_score                   # Esto mide lo bien separados que quedan los grupos
from sklearn.preprocessing import normalize                    # Esto deja cada vector con longitud 1

# ----------------------------------------------------------------- parámetros
# Esto son los ajustes del modelo. Se cambian aquí y en ningún otro sitio.
W_SOUP, W_OVERVIEW = 0.7, 0.3   # peso de cada bloque de texto
# Esto hace que las etiquetas (géneros, director, actores) pesen un 70 % y la sinopsis un 30 %
GENRE_REPEAT, DIRECTOR_REPEAT = 2, 3
# Esto repite los géneros 2 veces y el director 3 en el texto, para que pesen más
TOP_CAST = 3
# Esto indica cuántos actores principales se usan de cada película
SVD_DIM = 100
# Esto es el número de "temas" con que se resume cada película (100 números por película)
TOP_NEIGHBORS = 50
# Esto es cuántas películas parecidas se guardan para cada una
M_QUANTILE = 0.80               # m de la nota ponderada = percentil 80 de vote_count
# Esto fija cuántos votos hacen falta para fiarse de una nota (el 80 % de las películas tienen menos)
K_RANGE = range(10, 13)         # candidatos de k para KMeans (10–12, como en la documentación)
# Esto son los números de grupos que se prueban: 10, 11 y 12; se queda el que mejor separa
SEED = 42
# Esto es la semilla: hace que cada ejecución dé exactamente el mismo resultado


# ----------------------------------------------------------------- carga
def parse_list(value):
    """Columnas TMDB con JSON en texto -> lista de dicts. Tolera nulos y listas ya parseadas."""
    # Esto convierte una celda del CSV como '[{"id": 28, "name": "Action"}]' en una lista de Python
    if isinstance(value, list):
        return value                    # Esto devuelve la celda tal cual si ya era una lista
    if not isinstance(value, str) or not value.strip():
        return []                       # Esto devuelve una lista vacía si la celda está vacía
    try:
        return json.loads(value)        # Esto intenta leerla como JSON (comillas dobles)
    except json.JSONDecodeError:
        return ast.literal_eval(value)  # Esto la lee como lista de Python si venía con comillas simples


def load_movies(movies_path, credits_path=None):
    """movies_path: el CSV limpio (ya trae cast y crew) o el movies original.
    credits_path: solo si se usan los dos CSV originales de Kaggle."""
    # Esto carga el CSV y deja una tabla limpia con solo las columnas que necesita el modelo
    df = pd.read_csv(movies_path)       # Esto lee el CSV en una tabla
    if credits_path:
        # Esto une el CSV de créditos (reparto y equipo) si se usan los dos originales de Kaggle
        c = pd.read_csv(credits_path).rename(columns={"movie_id": "id"})[["id", "cast", "crew"]]
        df = df.merge(c, on="id", how="left", validate="one_to_one")
    faltan = {"id", "title", "overview", "genres", "keywords", "cast", "crew",
              "vote_average", "vote_count", "status", "release_date"} - set(df.columns)
    if faltan:
        # Esto para el programa con un mensaje claro si al CSV le falta alguna columna
        raise SystemExit(f"Al CSV le faltan columnas: {sorted(faltan)}")

    df = df.drop_duplicates("id")       # Esto quita las películas repetidas
    df = df[df["status"] == "Released"].copy()               # fuera las no estrenadas
    # Esto se queda solo con los nombres: ["Action", "Adventure", ...]
    df["genres"] = df["genres"].map(lambda v: [g["name"] for g in parse_list(v)])
    # Esto hace lo mismo con las palabras clave: ["space war", "future", ...]
    df["keywords"] = df["keywords"].map(lambda v: [k["name"] for k in parse_list(v)])
    crew = df["crew"].map(parse_list)
    # Esto busca en el equipo técnico a la persona cuyo trabajo es "Director"
    df["director"] = crew.map(lambda l: next((p["name"] for p in l if p.get("job") == "Director"), ""))
    # Esto ordena el reparto por importancia y se queda con los 3 primeros actores
    df["top_cast"] = df["cast"].map(
        lambda v: [p["name"] for p in sorted(parse_list(v), key=lambda p: p.get("order", 999))[:TOP_CAST]]
    )
    df["overview"] = df["overview"].fillna("")                    # Esto pone sinopsis vacía donde no hay
    df["vote_count"] = df["vote_count"].fillna(0).astype(int)     # Esto pone 0 votos donde no hay dato
    df["vote_average"] = df["vote_average"].fillna(0.0)           # Esto pone nota 0 donde no hay dato
    # Esto devuelve solo las columnas que usa el resto del script
    return df[["id", "title", "overview", "genres", "keywords", "director", "top_cast",
               "vote_average", "vote_count", "release_date"]].reset_index(drop=True)


# ----------------------------------------------------------------- features
def token(name):
    """'Christopher Nolan' -> 'christophernolan': un nombre propio = una sola palabra."""
    # Esto evita que "Christopher" Nolan y "Christopher" Reeve cuenten como la misma persona
    return re.sub(r"[^0-9a-z]", "", name.lower())


def build_soup(row):
    # Esto crea la "sopa" de una película: un texto con sus géneros, palabras clave, director y actores
    parts = []
    parts += [token(g) for g in row["genres"]] * GENRE_REPEAT      # Esto añade los géneros (2 veces)
    parts += [token(k) for k in row["keywords"]]                   # Esto añade las palabras clave
    if row["director"]:
        parts += [token(row["director"])] * DIRECTOR_REPEAT        # Esto añade el director (3 veces)
    parts += [token(a) for a in row["top_cast"]]                   # Esto añade los 3 actores principales
    return " ".join(p for p in parts if p)                         # Esto lo junta todo en un solo texto


def fit_text_matrix(df):
    # Esto convierte el texto de todas las películas en una gran tabla de números (TF-IDF)
    # TF-IDF: una palabra rara que comparten dos películas pesa mucho; una que sale en todas, casi nada
    soup_vec = TfidfVectorizer(min_df=2, token_pattern=r"\S+")
    # Esto prepara el traductor de la sopa (ignora palabras que solo aparecen en una película)
    over_vec = TfidfVectorizer(stop_words="english", min_df=2, max_df=0.5, ngram_range=(1, 2))
    # Esto prepara el de la sinopsis: quita palabras vacías ("the", "and"), las que salen en más de
    # la mitad de películas, y tiene en cuenta también parejas de palabras ("time travel")
    X_soup = soup_vec.fit_transform(df["soup"])          # Esto aprende el vocabulario de la sopa y la convierte
    X_over = over_vec.fit_transform(df["overview"])      # Esto hace lo mismo con la sinopsis
    X = hstack([X_soup * W_SOUP, X_over * W_OVERVIEW]).tocsr()
    # Esto junta las dos tablas con su peso (70 % sopa, 30 % sinopsis)
    return X, soup_vec, over_vec


def transform_text(df, soup_vec, over_vec):
    """Para películas nuevas: usa los vectorizadores ya entrenados (transform, nunca fit)."""
    # Esto convierte una película nueva con el vocabulario que ya se aprendió, sin reentrenar nada
    return hstack([soup_vec.transform(df["soup"]) * W_SOUP,
                   over_vec.transform(df["overview"]) * W_OVERVIEW]).tocsr()


def top_neighbors(E, ids, k=TOP_NEIGHBORS):
    """E ya normalizada: producto escalar = similitud coseno."""
    # Esto calcula, para cada película, sus 50 películas más parecidas
    S = E @ E.T                     # Esto compara todas las películas con todas (1 = idénticas, 0 = nada que ver)
    np.fill_diagonal(S, -1.0)       # Esto evita que una película salga como parecida a sí misma
    idx = np.argpartition(-S, k, axis=1)[:, :k]   # Esto saca rápido las 50 más parecidas de cada una (sin ordenar)
    rows = []
    for i in range(len(ids)):
        order = idx[i][np.argsort(-S[i, idx[i]])]  # Esto ordena esas 50 de más a menos parecida
        for r, j in enumerate(order, start=1):
            rows.append((ids[i], ids[j], float(S[i, j]), r))   # Esto apunta: película, vecina, parecido, puesto
    return pd.DataFrame(rows, columns=["movie_id", "neighbor_id", "similarity", "rank"])


def choose_k(E, k_fixed=None):
    # Esto decide en cuántos grupos (clusters) se dividen las películas
    if k_fixed:
        return k_fixed, {}          # Esto usa el número que se haya pasado con --k
    scores = {}
    for k in K_RANGE:
        # Esto prueba a agrupar con 10, 11 y 12 grupos
        labels = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit_predict(E)
        # Esto mide con la "silueta" lo bien separados que quedan (más alto = mejor)
        scores[k] = silhouette_score(E, labels, sample_size=min(3000, len(E)), random_state=SEED)
    return max(scores, key=scores.get), scores   # Esto se queda con el número de grupos que mejor separa


def embed_new_movies(new_df, model, E, ids, k=TOP_NEIGHBORS):
    """Películas que llegan por el buscador. new_df con las mismas columnas que load_movies().
    Devuelve sus vectores, su cluster y sus k vecinos dentro del catálogo, sin reentrenar."""
    # Esto coloca películas nuevas (de TMDB) en el modelo ya entrenado, sin repetir el entrenamiento
    new_df = new_df.copy()
    new_df["soup"] = new_df.apply(build_soup, axis=1)                     # Esto les crea su sopa
    e = normalize(model["svd"].transform(transform_text(new_df, model["soup_vec"], model["over_vec"])))
    # Esto las convierte en sus 100 números con los traductores y el resumen ya entrenados
    clusters = model["kmeans"].predict(e)       # Esto les asigna el grupo al que más se parecen
    S = e @ E.T                                 # Esto las compara con todo el catálogo
    rows = []
    for i, mid in enumerate(new_df["id"]):
        order = np.argsort(-S[i])[:k]           # Esto saca sus 50 películas más parecidas
        rows += [(mid, ids[j], float(S[i, j]), r) for r, j in enumerate(order, start=1)]
    return e, clusters, pd.DataFrame(rows, columns=["movie_id", "neighbor_id", "similarity", "rank"])


# ----------------------------------------------------------------- popularidad
def popularity(df):
    # Esto calcula la nota ponderada: una película con un 9 y 3 votos no vale más que una con 8 y 10.000
    C = float(df["vote_average"].mean())               # Esto es la nota media de todo el catálogo
    m = float(df["vote_count"].quantile(M_QUANTILE))   # Esto es el mínimo de votos para fiarse de una nota
    v, R = df["vote_count"], df["vote_average"]        # Esto son los votos y la nota de cada película
    wr = (v * R + m * C) / (v + m)
    # Esto acerca a la media las notas con pocos votos; con muchos votos manda la nota de la película
    wr_norm = (wr - wr.min()) / (wr.max() - wr.min())  # Esto pasa la nota ponderada a una escala de 0 a 1
    long_tail = v < v.median()
    # Esto marca como "cola larga" (poco vistas) las películas con menos votos que la mitad del catálogo
    return wr.round(4), wr_norm.round(4), long_tail, C, m


# ----------------------------------------------------------------- ficha del modelo
def huella(fichero):
    """Esto calcula el SHA-256 de un fichero (para saber si un artefacto ha cambiado)."""
    h = hashlib.sha256()
    with open(fichero, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def escribir_ficha(out, version, entrada, n_peliculas, k, scores, varianza, C, m, n_cola_larga):
    """Esto guarda modelo.json: qué versión es, con qué se entrenó y cómo salió."""
    ficha = {
        "version": version,
        "entrenado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datos": {"entrada": Path(entrada).name, "peliculas": int(n_peliculas)},
        "parametros": {"W_SOUP": W_SOUP, "W_OVERVIEW": W_OVERVIEW, "SVD_DIM": SVD_DIM, "k": int(k),
                       "TOP_NEIGHBORS": TOP_NEIGHBORS, "M_QUANTILE": M_QUANTILE, "SEED": SEED},
        "metricas": {"varianza_svd": round(float(varianza), 4),
                     "silueta": round(float(scores[k]), 4) if k in scores else None,
                     "C": round(float(C), 4), "m": float(m), "cola_larga": int(n_cola_larga)},
        "scikit_learn": sklearn.__version__,
        "ficheros": {f: huella(Path(out) / f) for f in
                     ("movies_features.parquet", "neighbors_top50.parquet", "embeddings.npy", "model.joblib")},
    }
    (Path(out) / "modelo.json").write_text(json.dumps(ficha, indent=2, ensure_ascii=False), encoding="utf-8")
    return ficha


# ----------------------------------------------------------------- principal
def main():
    # Esto es lo que se ejecuta al lanzar "python features.py": todo el proceso de principio a fin
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="CSV limpio con movies + credits ya unidos (tmdb_5000_clean.csv)")
    ap.add_argument("--movies", help="CSV original de películas (si no usas --csv)")
    ap.add_argument("--credits", help="CSV original de créditos (si no usas --csv)")
    ap.add_argument("--out", default="artefactos")
    ap.add_argument("--k", type=int, default=None, help="número de clusters fijo")
    ap.add_argument("--version", default="content-v1.0", help="versión que se guarda en modelo.json")
    a = ap.parse_args()                           # Esto lee las opciones escritas en la terminal
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)        # Esto crea la carpeta de artefactos si no existe

    # 1. Cargar las películas
    if a.csv:
        df = load_movies(a.csv)                   # Esto carga el CSV limpio (lo normal)
    elif a.movies and a.credits:
        df = load_movies(a.movies, a.credits)     # Esto carga los dos CSV originales de Kaggle
    else:
        ap.error("usa --csv tmdb_5000_clean.csv  (o --movies y --credits con los originales)")
    df["soup"] = df.apply(build_soup, axis=1)     # Esto crea la sopa de cada película

    # 2. Convertir cada película en 100 números (embeddings)
    X, soup_vec, over_vec = fit_text_matrix(df)   # Esto convierte el texto en la tabla TF-IDF
    svd = TruncatedSVD(n_components=SVD_DIM, random_state=SEED)
    E = normalize(svd.fit_transform(X))
    # Esto resume las miles de columnas en 100 "temas" y deja cada fila con longitud 1

    # 3. Agrupar las películas en familias (clusters)
    k, scores = choose_k(E, a.k)                  # Esto elige cuántos grupos hacer
    kmeans = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(E)   # Esto hace los grupos definitivos
    df["cluster_id"] = kmeans.labels_             # Esto apunta a qué grupo pertenece cada película

    # 4. Popularidad: nota ponderada y cola larga
    df["weighted_rating"], df["wr_norm"], df["long_tail"], C, m = popularity(df)

    # 5. Películas parecidas
    neighbors = top_neighbors(E, df["id"].to_numpy())   # Esto calcula las 50 más parecidas de cada una

    # 6. Guardar los artefactos
    df.drop(columns=["overview"]).to_parquet(out / "movies_features.parquet", index=False)
    # Esto guarda la tabla de películas con sus features (sin la sinopsis, que ya no hace falta)
    neighbors.to_parquet(out / "neighbors_top50.parquet", index=False)   # Esto guarda las películas parecidas
    np.save(out / "embeddings.npy", E.astype(np.float32))               # Esto guarda los 100 números de cada película
    joblib.dump({"soup_vec": soup_vec, "over_vec": over_vec, "svd": svd, "kmeans": kmeans,
                 "C": C, "m": m, "params": {"W_SOUP": W_SOUP, "W_OVERVIEW": W_OVERVIEW,
                                             "SVD_DIM": SVD_DIM, "k": k}},
                out / "model.joblib")
    # Esto guarda lo aprendido (vocabulario, resumen y grupos) para poder añadir películas nuevas sin reentrenar

    # Esto guarda modelo.json (versión, fecha, parámetros, métricas y huellas de los artefactos)
    escribir_ficha(out, a.version, a.csv or a.movies, len(df), k, scores, svd.explained_variance_ratio_.sum(),
                   C, m, int(df["long_tail"].sum()))

    # 7. Enseñar un resumen en la terminal
    print(f"Películas: {len(df)} · matriz TF-IDF: {X.shape} · varianza SVD: {svd.explained_variance_ratio_.sum():.2%}")
    if scores:
        print("Silueta por k:", {kk: round(s, 3) for kk, s in scores.items()}, "-> k =", k)
    print(f"Nota ponderada: C = {C:.2f}, m = {m:.0f} votos · cola larga: {int(df['long_tail'].sum())} películas")
    print("Clusters (tamaño · % de sus películas que tienen cada género):")
    for c, grupo in df.groupby("cluster_id"):
        # Esto enseña, para cada grupo, cuántas películas tiene y sus 3 géneros más frecuentes
        top = grupo["genres"].explode().value_counts().head(3) / len(grupo)   # % de películas del grupo
        print(f"  {c:>2} · {len(grupo):>4} películas · " + ", ".join(f"{g} {p:.0%}" for g, p in top.items()))
    print("Artefactos en", out.resolve())


if __name__ == "__main__":
    main()   # Esto arranca el proceso solo si se ejecuta el archivo directamente (no al importarlo)
