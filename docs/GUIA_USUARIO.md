# CineStart · Guía de usuario

CineStart te recomienda películas aunque acabes de llegar: con valorar tres ya tienes diez propuestas, y mejoran cada vez que valoras o descartas una.

## 1. Crear la cuenta
1. Abre la web (en local: http://localhost:8080) y pulsa **Crear cuenta**.
2. Elige un **alias** (3–30 caracteres: letras, números, punto, guion o guion bajo). Es tu nombre en CineStart; puede ser un seudónimo.
3. Escribe tu **email** y una **contraseña** (mínimo 8 caracteres; máximo 72 bytes, unos 70 caracteres normales).
4. Acepta el aviso de privacidad. Tu email se guarda aparte del resto de tus datos y nunca se muestra a nadie, tampoco al administrador.

> Si te equivocas 5 veces seguidas con la contraseña, tu alias queda bloqueado 15 minutos. Es para que nadie pueda probar contraseñas contra tu cuenta.

## 2. Primeros pasos (onboarding)
1. **Géneros favoritos** (opcional, hasta 3): sirven para escoger qué películas te enseñamos ahora.
2. **Valora al menos 3 películas** de 1 a 5 estrellas. Cuantas más valores, más se parecerán las recomendaciones a lo que te gusta.

## 3. Descubrir
- **Tus recomendaciones:** 10 películas. Las reglas garantizan variedad (como mucho 3 del mismo género) y al menos 2 «joyas» poco conocidas.
- **Joyas por descubrir:** solo películas con pocos votos que encajan contigo.
- En cada película: **valorar**, **añadir a Mi lista** o **No me interesa** (desaparece y la lista se recalcula al momento).

## 4. Buscar
Escribe un título, un director o un actor en la barra de arriba. Si la película no está en el catálogo de 4.800, CineStart la busca en TMDB y, al abrirla, la añade.

## 5. Tu biblioteca
- **Mi lista:** lo que quieres ver más tarde.
- **Mis valoraciones** (desde tu perfil): cambia o borra notas; tus recomendaciones se recalculan.
- **Mi cuenta:** cambia tus géneros o **borra tu cuenta** (se eliminan tus valoraciones, tu lista y tu email).

## 6. Panel de administración (solo rol admin)
En el menú de tu perfil → **Panel de administración**. Es de solo consulta:

| Pantalla | Qué enseña |
|---|---|
| Resumen | Los 4 KPIs del recomendador (cobertura, diversidad, novedad, aceptación) y su evolución en 7/30/90 días |
| Catálogo | Qué películas se recomiendan más y cuáles nunca |
| Usuarios | Alias, alta, valoraciones y estado; activar, desactivar o borrar cuentas (nunca se ven contraseñas ni emails) |
| Uso de la app | Registros, embudo de nuevos usuarios, valoraciones y descartes |

El estado técnico de la API (peticiones, tiempos, errores) está en `GET /admin/metricas` (ver README, «Operación y MLOps»).

## 7. Si algo falla
| Mensaje | Qué hacer |
|---|---|
| «No se ha podido conectar con el servidor» | La API no está en marcha: `./arrancar.sh` o `make estado` |
| «Demasiados intentos fallidos» | Espera el tiempo que indica |
| «Algo ha fallado» con botón Reintentar | Recarga; si sigue, avisa al equipo con la hora (en los logs de la API aparece el error con su id) |
| No salen pósters | Falta `TMDB_TOKEN` en `environment/.env` (es opcional) |
