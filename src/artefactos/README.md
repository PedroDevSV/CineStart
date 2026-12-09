# artefactos/

// Esto es lo que ha aprendido el modelo. Lo crea `features.py` a partir del CSV y lo usa `motor.py`.
// No se escribe a mano: son archivos binarios. Si cambia el CSV, se borran y se vuelven a generar con:

```bash
cd src/models
python features.py --csv ../../data/tmdb_5000_clean.csv --out ../artefactos/
```

// Esto tarda unos 5 segundos y siempre da el mismo resultado, porque usa una semilla fija (`SEED = 42`).
// La API los carga en memoria una sola vez, al arrancar; después ya no vuelve a leer el CSV.
// Para cambiar el modelo en uso es mejor `scripts/reentrenar.py`: entrena aparte, pasa las pruebas y compara antes de sustituir.

---

## modelo.json · ficha del modelo

// Esto dice qué versión de modelo es y cómo se entrenó. Lo escribe `features.py` en cada entrenamiento.

| Campo | Qué es |
|---|---|
| `version` | // Esto es el nombre de la versión (`content-v1.0`); la API lo enseña en `/salud` y lo guarda con cada recomendación |
| `entrenado` | // Esto es la fecha del entrenamiento (UTC) |
| `datos` | // Esto es el CSV de entrada y cuántas películas salieron |
| `parametros` | // Esto son los ajustes usados (pesos del texto, dimensiones, k, semilla…) |
| `metricas` | // Esto es cómo salió: varianza del SVD, silueta de los clusters, C y m de la nota ponderada, cuántas de cola larga |
| `scikit_learn` | // Esto es la versión de scikit-learn con la que se generó `model.joblib` |
| `ficheros` | // Esto es la huella SHA-256 de cada artefacto: si un fichero cambia, cambia su huella |

---

## movies_features.parquet · 1 MB

// Esto es la tabla de películas ya preparada para el modelo: 4.795 filas (una por película) y 14 columnas.

| Columna | Qué es | Ejemplo (Avatar) |
|---|---|---|
| `id` | // Esto es el id de la película en TMDB | `19995` |
| `title` | // Esto es el título | `Avatar` |
| `genres` | // Esto son sus géneros, en inglés | `Action, Adventure, Fantasy, Science Fiction` |
| `keywords` | // Esto son sus palabras clave de TMDB | `culture clash, future, space war…` |
| `director` | // Esto es quién la dirigió | `James Cameron` |
| `top_cast` | // Esto son sus 3 actores principales | `Sam Worthington, Zoe Saldana, Sigourney Weaver` |
| `vote_average` | // Esto es su nota media en TMDB (0 a 10) | `7.2` |
| `vote_count` | // Esto es cuántos votos tiene | `11800` |
| `release_date` | // Esto es su fecha de estreno | `2009-12-10` |
| `soup` | // Esto es la "sopa": géneros, palabras clave, director y actores juntos en un texto | `action adventure … jamescameron …` |
| `cluster_id` | // Esto es el grupo (de 0 a 11) en que la colocó K-means | `7` |
| `weighted_rating` | // Esto es su nota ponderada (corrige las notas con pocos votos) | `7.1168` |
| `wr_norm` | // Esto es la nota ponderada pasada a una escala de 0 a 1; es la "popularidad" del motor | `0.6619` |
| `long_tail` | // Esto dice si es poco vista (menos votos que la mitad del catálogo) | `False` |

// Esto lo usa `motor.py` para saber de cada película sus géneros, su popularidad, su grupo y si es poco vista.

## embeddings.npy · 1,9 MB

// Esto es una matriz de 4.795 × 100 números decimales: los "100 números" que resumen cada película.
// Esto sale de pasar la sopa y la sinopsis por TF-IDF y resumirlo con SVD en 100 "temas".
// Esto está en el mismo orden que `movies_features.parquet`: la fila 0 es Avatar en los dos archivos.
// Esto tiene cada fila con longitud 1, así que multiplicar dos filas da directamente su parecido
// (similitud coseno): 1 = iguales, 0 = nada que ver.
// Esto lo usa el motor para crear el perfil del usuario, recomendar y buscar películas similares.

## neighbors_top50.parquet · 2,5 MB

// Esto es, para cada película, la lista de sus 50 películas más parecidas, ya calculada.
// Esto tiene 239.750 filas (4.795 películas × 50 vecinas) y 4 columnas:

| Columna | Qué es | Ejemplo |
|---|---|---|
| `movie_id` | // Esto es la película de origen | `19995` (Avatar) |
| `neighbor_id` | // Esto es una de sus películas parecidas | `76757` (Jupiter Ascending) |
| `similarity` | // Esto es cuánto se parecen (de 0 a 1) | `0.799` |
| `rank` | // Esto es el puesto: 1 = la más parecida | `1` |

// Esto sirve para consultar las parecidas sin calcularlas. Ahora el motor las calcula al momento con
// `embeddings.npy` (tarda menos de 1 ms), así que este archivo queda como referencia y para análisis.

## model.joblib · 20 MB

// Esto guarda lo aprendido en el entrenamiento, para tratar películas NUEVAS igual que las del CSV
// sin volver a entrenar. Es un diccionario de Python con:

| Clave | Qué es |
|---|---|
| `soup_vec` | // Esto es el traductor de la sopa a números (TF-IDF), con su vocabulario de 7.298 palabras |
| `over_vec` | // Esto es el traductor de la sinopsis a números, con su vocabulario de 17.459 palabras y parejas de palabras |
| `svd` | // Esto es el resumidor que pasa todas esas columnas a 100 números |
| `kmeans` | // Esto son los 12 grupos, para colocar una película nueva en el que más se parezca |
| `C` | // Esto es la nota media del catálogo (6,09), para la nota ponderada |
| `m` | // Esto es el mínimo de votos para fiarse de una nota (959), para la nota ponderada |
| `params` | // Esto son los ajustes con que se entrenó: pesos 0,7 y 0,3, 100 dimensiones y 12 grupos |

// Esto lo usa `motor.anadir_pelicula()` cuando alguien abre una película que llega del buscador de TMDB.

---

## Avisos

// Esto se generó con scikit-learn 1.7. Si se carga con otra versión, sale un aviso
// (`InconsistentVersionWarning`) y conviene regenerar los artefactos con la versión instalada.
// Esto no recoge las películas añadidas desde TMDB mientras la API está encendida:
// esas viven solo en memoria hasta que se regeneran los artefactos.
