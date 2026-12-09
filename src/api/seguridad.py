"""Contraseñas (bcrypt), token JWT, límite de intentos de login y las dependencias get_user / require_admin."""
import threading
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import db

_bearer = HTTPBearer(auto_error=False)
MAX_BYTES_CLAVE = 72     # bcrypt solo usa los primeros 72 bytes: más largo se rechaza para no engañar al usuario


def clave_valida(password: str) -> str | None:
    """Devuelve el motivo si la contraseña no vale, o None si vale."""
    if len(password) < 8:
        return "La contraseña debe tener al menos 8 caracteres."
    if len(password.encode()) > MAX_BYTES_CLAVE:
        return "La contraseña es demasiado larga (máximo 72 bytes)."
    return None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def password_ok(password: str, hashed: str) -> bool:
    if len(password.encode()) > MAX_BYTES_CLAVE:
        return False
    try:
        return bcrypt.checkpw(password.encode(), (hashed or "").encode())
    except ValueError:      # hash con formato no válido (p. ej. los de ejemplo de users.csv)
        return False


class LimiteIntentos:
    """Cuenta los logins fallidos por clave (alias o IP). Con `maximo` fallos dentro de la ventana,
    esa clave queda bloqueada `minutos`. Vive en memoria: vale porque la API corre con un solo worker."""

    def __init__(self, maximo: int, minutos: int):
        self.maximo, self.ventana = maximo, minutos * 60
        self._fallos: dict[str, list[float]] = {}
        self._cerrojo = threading.Lock()

    def _recientes(self, clave, ahora):
        fallos = [t for t in self._fallos.get(clave, []) if ahora - t < self.ventana]
        if fallos:
            self._fallos[clave] = fallos
        else:
            self._fallos.pop(clave, None)
        return fallos

    def segundos_bloqueado(self, *claves) -> int:
        """0 si se puede intentar; si no, los segundos que faltan para poder volver a intentarlo."""
        ahora = time.monotonic()
        with self._cerrojo:
            espera = 0
            for c in claves:
                f = self._recientes(c, ahora)
                if len(f) >= self.maximo:
                    espera = max(espera, int(self.ventana - (ahora - f[0])) + 1)
            return espera

    def fallo(self, *claves):
        ahora = time.monotonic()
        with self._cerrojo:
            for c in claves:
                self._recientes(c, ahora)
                self._fallos.setdefault(c, []).append(ahora)

    def acierto(self, *claves):
        with self._cerrojo:
            for c in claves:
                self._fallos.pop(c, None)

    def vaciar(self):
        with self._cerrojo:
            self._fallos.clear()


# por alias: frena a quien prueba claves contra una cuenta; por IP (más margen): a quien prueba muchas cuentas
limite_login = LimiteIntentos(config.LOGIN_MAX_FALLOS, config.LOGIN_BLOQUEO_MIN)
limite_ip = LimiteIntentos(config.LOGIN_MAX_FALLOS * 4, config.LOGIN_BLOQUEO_MIN)


def crear_token(user_id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=config.JWT_DIAS)
    return jwt.encode({"sub": str(user_id), "exp": exp}, config.JWT_SECRET, algorithm="HS256")


def get_user(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if not cred:
        raise HTTPException(401, "Inicia sesión para continuar.")
    try:
        user_id = int(jwt.decode(cred.credentials, config.JWT_SECRET, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Tu sesión ha caducado. Vuelve a entrar.")
    user = db.fila("SELECT id, alias, role, active, created_at FROM users WHERE id = %s", (user_id,))
    if not user:
        raise HTTPException(401, "Tu sesión ha caducado. Vuelve a entrar.")
    if not user["active"]:
        raise HTTPException(403, "Esta cuenta está desactivada.")
    return user


def get_user_opcional(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict | None:
    """Para rutas públicas (la portada de entrar/registrarse pinta pósters sin sesión)."""
    return get_user(cred) if cred else None


def require_admin(user: dict = Depends(get_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Solo para administradores.")
    return user
