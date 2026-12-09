"""
CineStart · Motor híbrido de recomendación (contenido + popularidad + reglas).

Usa los artefactos que genera features.py y habla en el mismo idioma que la web:
ids de película de TMDB y géneros por id de TMDB (878 = Ciencia ficción, etc.).

    from motor import Motor
    motor = Motor("artefactos/")            # una sola vez, al arrancar la API

    motor.recomendar(valoraciones={27205: 5, 157336: 4}, descartes=[680],
                     en_lista=[155], generos_fav=[878], n=10)
    motor.similares(27205, n=12)
    motor.onboarding(generos=[878, 53], n=20)
    motor.anadir_pelicula({...})            # película nueva que llega desde TMDB

Fórmula
    score = w_c · parecido + w_p · popularidad + bonus
    w_c = n / (n + 3)     w_p = 3 / (n + 3)     (n = nº de valoraciones del usuario)
    parecido     = coseno entre el perfil del usuario y la película
    popularidad  = nota ponderada normalizada (wr_norm)
    bonus        = +0,05 si es de cola larga · +0,08 si es de un género favorito

Reglas
    1. Fuera lo valorado, lo descartado y lo que está en Mi lista
    2. Máximo 3 películas por género principal
    3. Al menos 2 de cola larga en el top-10
"""
# Este archivo es el recomendador. La API lo carga una vez al arrancar y le pregunta
# qué recomendar, qué películas se parecen a otra y qué enseñar en el onboarding.

import json                # Esto lee la ficha del modelo (modelo.json)
from pathlib import Path   # Esto maneja rutas de carpetas y archivos

import joblib              # Esto carga del disco el modelo entrenado (model.joblib)
import numpy as np         # Esto hace los cálculos con matrices de números
import pandas as pd        # Esto lee la tabla de películas (parquet)

VERSION = "content-v1.0"
# Esto es el nombre de la versión del modelo; la API lo envía a la web y se ve en el panel de administración

# --- parámetros (cambiarlos aquí y en ningún otro sitio)
K = 3                   # valoraciones a partir de las cuales pesa más el gusto que la popularidad
BONUS_COLA = 0.05
# Esto es el empujón extra que reciben las películas poco vistas, para que no salgan siempre las mismas
BONUS_GENERO = 0.08
# Esto es el empujón extra que reciben las películas de los géneros favoritos del usuario
MAX_POR_GENERO = 3
# Esto es el máximo de películas del mismo género principal en una lista
MIN_COLA_LARGA = 2      # en listas de 10 o más
VOTOS_ONBOARDING = 1200  # en el onboarding solo películas conocidas

# Peso de cada señal en el perfil: 5★ +2 · 4★ +1 · 3★ 0 · 2★ −1 · 1★ −2 · descarte −1
PESO_DESCARTE = -1.0
# Esto hace que "No me interesa" reste en el perfil, como una valoración de 2 estrellas

# Géneros de TMDB: nombre en el CSV -> id que usa la web y la API de TMDB
GENEROS = {
    "Action": 28, "Adventure": 12, "Animation": 16, "Comedy": 35, "Crime": 80,
    "Documentary": 99, "Drama": 18, "Family": 10751, "Fantasy": 14, "Foreign": 10769,
    "History": 36, "Horror": 27, "Music": 10402, "Mystery": 9648, "Romance": 10749,
    "Science Fiction": 878, "TV Movie": 10770, "Thriller": 53, "War": 10752, "Western": 37,
}
# Esto traduce los géneros del CSV (en texto) a los números que usan la web y TMDB


class Motor:
    # Esto es el recomendador: guarda en memoria todo lo que necesita y responde al momento
    def __init__(self, carpeta_artefactos):
        # Esto carga los artefactos una sola vez y prepara listas rápidas de consultar
        carpeta = Path(carpeta_artefactos)
        # Esto lee la ficha del modelo (versión, fecha, métricas, huellas) que escribe features.py
        ficha = carpeta / "modelo.json"
        self.info = json.loads(ficha.read_text(encoding="utf-8")) if ficha.exists() else {"version": VERSION}
        self.version = self.info.get("version", VERSION)
        pelis = pd.read_parquet(carpeta / "movies_features.parquet")   # Esto lee la tabla de películas
        self.E = np.load(carpeta / "embeddings.npy").astype(np.float32)   # filas normalizadas
        # Esto carga los 100 números de cada película (una fila por película)
        self.modelo = joblib.load(carpeta / "model.joblib")              # para películas nuevas
        # Esto carga lo aprendido en el entrenamiento, para poder añadir películas nuevas

        pelis["genre_ids"] = pelis["genres"].map(lambda gs: [GENEROS[g] for g in gs if g in GENEROS])
        # Esto pasa los géneros de cada película de texto a número
        self.ids = pelis["id"].to_numpy()                                 # Esto es el id TMDB de cada fila
        self.fila = {int(mid): i for i, mid in enumerate(self.ids)}       # Esto dice en qué fila está cada id
        self.genero_principal = pelis["genre_ids"].map(lambda g: g[0] if g else 0).to_numpy()
        # Esto guarda el primer género de cada película (0 si no tiene ninguno)
        self.generos = pelis["genre_ids"].tolist()                        # Esto guarda todos sus géneros
        self.popularidad = pelis["wr_norm"].to_numpy(dtype=np.float32)    # Esto es la nota ponderada de 0 a 1
        self.cola_larga = pelis["long_tail"].to_numpy(dtype=bool)         # Esto dice si es poco vista
        self.votos = pelis["vote_count"].to_numpy()                       # Esto es cuántos votos tiene
        self.nota = pelis["weighted_rating"].to_numpy(dtype=np.float32)   # Esto es la nota ponderada
        self.cluster = pelis["cluster_id"].to_numpy()                     # Esto es su grupo (cluster)
        # para colocar películas nuevas en la misma escala
        self._wr_min, self._wr_max = float(self.nota.min()), float(self.nota.max())
        # Esto guarda la nota más baja y la más alta, para pasar a 0-1 la de películas nuevas
        self._mediana_votos = float(np.median(self.votos))
        # Esto guarda la mediana de votos, para decidir si una película nueva es poco vista

    # ------------------------------------------------------------------ recomendar
    def recomendar(self, valoraciones, descartes=(), en_lista=(), generos_fav=(), n=10, solo_cola_larga=False):
        """
        valoraciones : {movie_id: estrellas 1-5}
        descartes    : ids marcados como «No me interesa»
        en_lista     : ids guardados en Mi lista
        generos_fav  : ids de género elegidos en el onboarding
        Devuelve [{"id": movie_id, "score": float}] ordenado de mejor a peor.
        """
        # Esto calcula las n mejores películas para un usuario a partir de lo que ha hecho en la web
        valoraciones = {int(k): int(v) for k, v in valoraciones.items() if int(k) in self.fila}
        # Esto ignora las valoraciones de películas que el motor no conoce
        descartes = [int(d) for d in descartes if int(d) in self.fila]
        # Esto hace lo mismo con los descartes

        # 1. perfil del usuario
        señales = [(mid, estrellas - 3) for mid, estrellas in valoraciones.items() if estrellas != 3]
        # Esto convierte las estrellas en pesos: 5★ = +2, 4★ = +1, 2★ = −1, 1★ = −2 (3★ no dice nada)
        señales += [(mid, PESO_DESCARTE) for mid in descartes]
        # Esto añade los descartes como peso −1
        if señales:
            perfil = sum(peso * self.E[self.fila[mid]] for mid, peso in señales)
            # Esto suma los números de cada película multiplicados por su peso: lo que gusta suma, lo que no, resta
            norma = float(np.linalg.norm(perfil))
            parecido = self.E @ (perfil / norma) if norma else np.zeros(len(self.E), np.float32)
            # Esto compara el perfil con todas las películas (de −1 = opuesta a 1 = igual a tu gusto)
        else:
            parecido = np.zeros(len(self.E), np.float32)
            # Esto deja el parecido a 0 si el usuario no ha valorado nada todavía

        # 2. puntuación
        nv = len(valoraciones)                       # Esto es cuántas películas ha valorado
        w_c, w_p = nv / (nv + K), K / (nv + K)
        # Esto reparte el peso: con 0 valoraciones manda la popularidad; con 3, mitad y mitad; con muchas, el gusto
        score = w_c * parecido + w_p * self.popularidad
        # Esto da a cada película su puntuación: parecido con tu gusto + popularidad
        score = score + BONUS_COLA * self.cola_larga
        # Esto suma el empujón a las poco vistas
        if generos_fav:
            fav = set(int(g) for g in generos_fav)
            score = score + BONUS_GENERO * np.array([bool(fav.intersection(g)) for g in self.generos])
            # Esto suma el empujón a las películas que tienen alguno de tus géneros favoritos

        # 3. reglas
        vistas = set(valoraciones) | set(descartes) | {int(x) for x in en_lista}
        # Esto junta todo lo que el usuario ya conoce: valorado, descartado o guardado en Mi lista
        candidatas = [i for i in np.argsort(-score)
                      if int(self.ids[i]) not in vistas and (not solo_cola_larga or self.cola_larga[i])]
        # Esto ordena las películas de mayor a menor puntuación y quita las ya vistas
        # (y, si se piden "joyas por descubrir", deja solo las poco vistas)

        top, por_genero = [], {}
        for i in candidatas:
            g = self.genero_principal[i]
            if por_genero.get(g, 0) < MAX_POR_GENERO:
                # Esto coge la película solo si su género principal aún no tiene 3 en la lista
                top.append(i)
                por_genero[g] = por_genero.get(g, 0) + 1   # Esto cuenta cuántas lleva de ese género
                if len(top) == n:
                    break                                  # Esto para al llegar a las n películas

        if not solo_cola_larga and n >= 10:
            # Esto asegura que en listas de 10 o más haya al menos 2 películas poco vistas
            # sale la popular con peor score y entra la mejor de cola larga que no rompa el máximo por género
            while int(self.cola_larga[top].sum()) < MIN_COLA_LARGA:
                populares = [i for i in top if not self.cola_larga[i]]
                if not populares:
                    break
                sale = populares[-1]                       # Esto elige la popular con peor puntuación
                por_genero[self.genero_principal[sale]] -= 1
                entra = next((i for i in candidatas if self.cola_larga[i] and i not in top
                              and por_genero.get(self.genero_principal[i], 0) < MAX_POR_GENERO), None)
                # Esto busca la mejor poco vista que no rompa la regla de 3 por género
                if entra is None:
                    por_genero[self.genero_principal[sale]] += 1
                    break                                  # Esto se rinde si no hay ninguna que encaje
                top[top.index(sale)] = entra               # Esto cambia una por otra
                por_genero[self.genero_principal[entra]] = por_genero.get(self.genero_principal[entra], 0) + 1
            top.sort(key=lambda i: -score[i])              # Esto vuelve a ordenar la lista por puntuación

        return [{"id": int(self.ids[i]), "score": round(float(score[i]), 4)} for i in top]
        # Esto devuelve los ids de TMDB con su puntuación, de mejor a peor

    # ------------------------------------------------------------------ ficha
    def similares(self, movie_id, n=12):
        """Las n películas más parecidas (para «Películas similares» en la ficha)."""
        # Esto busca las películas más parecidas a una dada
        i = self.fila.get(int(movie_id))
        if i is None:
            return []                       # Esto devuelve una lista vacía si el motor no conoce la película
        sim = self.E @ self.E[i]            # Esto compara esa película con todas las demás
        sim[i] = -1                         # Esto evita que salga ella misma
        return [int(self.ids[j]) for j in np.argsort(-sim)[:n]]   # Esto devuelve las n más parecidas

    # ------------------------------------------------------------------ onboarding
    def onboarding(self, generos=(), n=20):
        """~20 películas conocidas y variadas: 2 por cluster, empezando por los clusters
        más cercanos a los géneros elegidos y, dentro de cada uno, las de esos géneros."""
        # Esto elige las películas que se enseñan al registrarse para que el usuario las valore
        fav = set(int(g) for g in generos)
        conocidas = np.where(self.votos >= VOTOS_ONBOARDING)[0]
        # Esto se queda solo con películas conocidas (1.200 votos o más), que es fácil haber visto

        def encaja(i):
            return bool(fav.intersection(self.generos[i]))   # Esto dice si la película es de un género elegido

        grupos = {}
        for i in conocidas:
            grupos.setdefault(self.cluster[i], []).append(i)   # Esto reparte las películas por su grupo
        for c in grupos:   # dentro del cluster: primero las de sus géneros, luego por nota
            grupos[c].sort(key=lambda i: (not encaja(i), -self.nota[i]))
        afinidad = {c: np.mean([encaja(i) for i in lista]) for c, lista in grupos.items()}
        # Esto mide qué parte de cada grupo es de los géneros elegidos
        orden = sorted(grupos, key=lambda c: -afinidad[c])
        # Esto ordena los grupos: primero los más cercanos a los gustos del usuario

        elegidas = []
        for c in orden:
            elegidas += grupos[c][:2]          # Esto coge 2 películas de cada grupo, para que haya variedad
        for c in orden:    # si faltan, una más de los clusters más afines
            if len(elegidas) >= n:
                break
            elegidas += grupos[c][2:3]
        elegidas = elegidas[:n]                # Esto se queda con 20
        rng = np.random.default_rng(len(elegidas))   # mezcla fija para no agruparlas por cluster
        rng.shuffle(elegidas)                  # Esto las mezcla para que no salgan agrupadas
        return [int(self.ids[i]) for i in elegidas]

    # ------------------------------------------------------------------ películas nuevas
    def anadir_pelicula(self, peli):
        """
        Mete en el motor una película que llega desde TMDB al buscarla, sin reentrenar.
        peli: {"id", "title", "overview", "genres": ["Drama", ...], "keywords": [...],
               "director", "top_cast": [...], "vote_average", "vote_count"}
        Las listas usan los nombres en inglés de TMDB, igual que el CSV.
        """
        # Esto añade al motor una película que no estaba en el CSV, para que se pueda recomendar
        try:
            from features import build_soup, transform_text
        except ImportError:  # si motor.py está dentro de un paquete
            from .features import build_soup, transform_text
        # Esto reutiliza las funciones de features.py, para tratarla exactamente igual que al entrenar

        mid = int(peli["id"])
        if mid in self.fila:
            return                              # Esto no hace nada si la película ya estaba
        df = pd.DataFrame([{**{"overview": "", "genres": [], "keywords": [], "director": "",
                               "top_cast": [], "vote_average": 0.0, "vote_count": 0}, **peli}])
        # Esto pone la película en una tabla, rellenando con valores vacíos lo que no venga
        df["soup"] = df.apply(build_soup, axis=1)                       # Esto le crea su sopa
        m = self.modelo
        e = m["svd"].transform(transform_text(df, m["soup_vec"], m["over_vec"]))
        # Esto la convierte en sus 100 números con el modelo ya entrenado
        e = (e / (np.linalg.norm(e, axis=1, keepdims=True) + 1e-12)).astype(np.float32)
        # Esto deja el vector con longitud 1, como los demás

        v, r = float(df.at[0, "vote_count"]), float(df.at[0, "vote_average"])
        wr = (v * r + m["m"] * m["C"]) / (v + m["m"])
        # Esto calcula su nota ponderada con la misma fórmula y las mismas constantes que el resto
        wr_norm = min(max((wr - self._wr_min) / (self._wr_max - self._wr_min), 0.0), 1.0)
        # Esto la pasa a la escala 0-1 del catálogo
        gids = [GENEROS[g] for g in df.at[0, "genres"] if g in GENEROS]   # Esto pasa sus géneros a número

        # Esto añade la película al final de cada lista del motor
        self.E = np.vstack([self.E, e])
        self.ids = np.append(self.ids, mid)
        self.fila[mid] = len(self.ids) - 1
        self.genero_principal = np.append(self.genero_principal, gids[0] if gids else 0)
        self.generos.append(gids)
        self.popularidad = np.append(self.popularidad, np.float32(wr_norm))
        self.cola_larga = np.append(self.cola_larga, v < self._mediana_votos)
        self.votos = np.append(self.votos, int(v))
        self.nota = np.append(self.nota, np.float32(wr))
        self.cluster = np.append(self.cluster, int(m["kmeans"].predict(e.astype(np.float64))[0]))
        # Esto le asigna el grupo (cluster) al que más se parece
