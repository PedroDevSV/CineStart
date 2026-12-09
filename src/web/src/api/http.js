import { API_URL, TOKEN_KEY } from './config.js';
import { storage } from '../lib/storage.js';

export class ApiError extends Error {
  constructor(status, message, details) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

const TIMEOUT_MS = 20000; // si la API no responde en 20 s se corta la petición y se avisa

function mensajeServidor(status) {
  if (status === 429) return 'Demasiadas peticiones. Espera un momento y vuelve a intentarlo.';
  if (status === 503) return 'El servicio no está disponible ahora mismo. Inténtalo en unos minutos.';
  if (status >= 500) return 'Ha fallado algo en el servidor. Inténtalo de nuevo.';
  return `Error ${status}`;
}

/**
 * Cliente HTTP para la API FastAPI.
 * - Añade el JWT (Authorization: Bearer) si hay sesión.
 * - Corta la petición si tarda más de TIMEOUT_MS.
 * - Convierte los errores de FastAPI ({ detail }) en ApiError con un mensaje legible.
 */
export async function http(path, { method = 'GET', body, query, signal } = {}) {
  const url = new URL(API_URL + path);
  if (query) {
    Object.entries(query).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
    });
  }
  const token = storage.get(TOKEN_KEY);
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  const corte = new AbortController();
  const reloj = setTimeout(() => corte.abort(), TIMEOUT_MS);
  const alCancelar = () => corte.abort();
  signal?.addEventListener('abort', alCancelar);

  let res;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: corte.signal,
    });
  } catch (err) {
    if (signal?.aborted) throw err; // la canceló la propia pantalla (p. ej. al cambiar de búsqueda)
    if (err.name === 'AbortError') throw new ApiError(0, 'El servidor está tardando demasiado. Inténtalo de nuevo.');
    throw new ApiError(0, 'No se ha podido conectar con el servidor. Comprueba tu conexión.');
  } finally {
    clearTimeout(reloj);
    signal?.removeEventListener('abort', alCancelar);
  }

  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    // Token caducado o cuenta desactivada: AuthContext cierra la sesión.
    if (res.status === 401 && token) window.dispatchEvent(new Event('cinestart:unauthorized'));
    const detail = data?.detail;
    const message =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg).join(' · ')
          : mensajeServidor(res.status);
    throw new ApiError(res.status, message, detail);
  }
  return data;
}
