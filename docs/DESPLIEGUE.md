# CineStart · Despliegue

**Estado:** CineStart **no está desplegado en un servidor público**. La versión final se ejecuta con Docker Compose en local (`./arrancar.sh`) o contra las bases de datos en la nube (`./arrancar.sh nube`). Este documento justifica la decisión y deja el despliegue preparado.

## Por qué no se ha desplegado
1. **No hay usuarios reales**: es un proyecto académico; publicar la web no aporta datos nuevos (el panel se prueba con `simular_uso.py`).
2. **Licencia de TMDB**: uso no comercial con atribución; una URL pública abierta exigiría revisar sus condiciones y la cuota de la API.
3. **Coste y mantenimiento** tras el curso: una instancia sin uso seguiría consumiendo o caducando.
4. **Las piezas con estado ya están en la nube**: PostgreSQL en **Neon** y MongoDB en **Atlas** (plan gratuito). Solo faltaría alojar dos contenedores sin estado (API y web).

## Cómo se desplegaría (probado en local, no publicado)
Las dos imágenes ya existen (`environment/api.Dockerfile`, `environment/web.Dockerfile`) y la CI comprueba en cada cambio que se construyen y arrancan.

| Pieza | Dónde | Cómo |
|---|---|---|
| Base relacional | Neon (ya en uso) | Sin cambios. `DATABASE_URL` con `sslmode=require` |
| Documentos | MongoDB Atlas (ya en uso) | Sin cambios. Añadir la IP de salida del proveedor (o `0.0.0.0/0` con usuario de mínimos permisos, `cinestart_api`) en *Network Access* |
| API | Render (Web Service con Docker) u otro PaaS de contenedores | Desde el repo, `environment/api.Dockerfile`, contexto raíz; variables de `environment/.env.example` como secretos; health check `/salud` |
| Web | Render (Static Site) o nginx en contenedor | `npm run build` con `VITE_API_URL=https://<api>`; o la imagen `web.Dockerfile` |
| CORS | API | `CORS_ORIGINS=https://<web>` |
| HTTPS | Proveedor | Certificado automático |

Pasos: 1) crear el servicio de la API apuntando al repo y al Dockerfile; 2) cargar los secretos (`JWT_SECRET`, `DATABASE_URL`, `MONGO_URI`, `TMDB_TOKEN`, `CORS_ORIGINS`); 3) crear la web con la URL de la API; 4) comprobar `/salud`; 5) crear el admin con `herramientas/crear_admin.py` desde la consola del servicio.

## Coste estimado (precios consultados en diciembre de 2026)
| Pieza | Plan | Coste | Límites que importan |
|---|---|---|---|
| Neon | Free | 0 € | 1 GB por proyecto, 100 CU-horas/mes, se suspende tras 5 min sin uso |
| MongoDB Atlas | Free (M0) | 0 € | 512 MB compartidos (el volcado de `movie_details` ocupa unos 36 MB sin comprimir) |
| API | Render Free | 0 € | Se duerme tras 15 min sin tráfico y tarda ~1 min en despertar; puede reiniciarse en cualquier momento |
| API | Render Starter (0,5 CPU, 512 MB) | ~7 $/mes | Siempre encendida. La API ocupa ~310 MB de RAM medidos (catálogo + motor en memoria): cabe, con poco margen |
| Web | Render Static Site | 0 € | — |
| **Total** | | **0 €** de demostración · **~7 $/mes** siempre disponible | |

## Limitaciones de un despliegue así
- **Un solo worker**: el catálogo, el motor y el límite de intentos viven en memoria. Para escalar haría falta sacarlos (Redis o la base de datos) y no se ha hecho.
- **Plan gratuito con arranque en frío**: la primera petición tras un rato sin uso tarda ~1 min (Render) más la reactivación de Neon.
- **Películas añadidas desde TMDB** se guardan en Neon y Mongo, pero el motor solo las conoce hasta el siguiente reinicio, hasta reentrenar.
- **Sin copias de seguridad propias**: dependen del plan gratuito de Neon y Atlas.
- **Sin CSP estricta ni revocación de tokens**: aceptable para una demo, no para producción.
