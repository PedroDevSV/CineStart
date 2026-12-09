"""Registro, login, «yo» y géneros favoritos."""
import logging
import re

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import catalogo
import db
import mongo
from seguridad import clave_valida, crear_token, get_user, hash_password, limite_ip, limite_login, password_ok

log = logging.getLogger("cinestart")
router = APIRouter()
ALIAS = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Registro(BaseModel):
    alias: str = Field(max_length=60)
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class Login(BaseModel):
    alias: str = Field(max_length=60)
    password: str = Field(max_length=200)


class Generos(BaseModel):
    genre_ids: list[int] = Field(max_length=10)


def usuario_publico(u):
    """El objeto `user` que espera la web."""
    n = db.fila("SELECT count(*) AS n FROM ratings WHERE user_id = %s", (u["id"],))["n"]
    generos = [r["genre_id"] for r in db.filas("SELECT genre_id FROM user_genre WHERE user_id = %s", (u["id"],))]
    return {
        "id": u["id"], "alias": u["alias"], "email": mongo.email_de(u["id"]), "role": u["role"],
        "genre_ids": generos, "created_at": db.iso(u["created_at"]),
        "onboarded": u["role"] == "admin" or n >= 3, "ratings_count": n,
    }


@router.post("/auth/registro", status_code=201)
def registro(datos: Registro):
    alias, email = datos.alias.strip(), datos.email.strip().lower()
    errores = []
    if not ALIAS.match(alias):
        errores.append("El alias debe tener entre 3 y 30 caracteres: letras, números, punto, guion o guion bajo.")
    if not EMAIL.match(email):
        errores.append("Introduce un email válido.")
    if (motivo := clave_valida(datos.password)):
        errores.append(motivo)
    if errores:
        raise HTTPException(422, " · ".join(errores))
    if db.fila("SELECT 1 FROM users WHERE lower(alias) = lower(%s)", (alias,)):
        raise HTTPException(409, "Ese alias ya está en uso. Prueba con otro.")
    if mongo.email_existe(email):
        raise HTTPException(409, "Ya hay una cuenta con ese email.")
    clave = hash_password(datos.password)
    try:
        with db.transaccion() as c:
            nuevo_id = db.siguientes_ids(c, "users")[0]
            u = c.execute("""INSERT INTO users (id, alias, password_hash, role, active, created_at)
                             VALUES (%s, %s, %s, 'user', true, %s) RETURNING id, alias, role, active, created_at""",
                          (nuevo_id, alias, clave, db.ahora())).fetchone()
    except psycopg.errors.UniqueViolation:     # dos registros a la vez con el mismo alias
        raise HTTPException(409, "Ese alias ya está en uso. Prueba con otro.")
    try:
        mongo.guardar_email(u["id"], email)   # el email (IIP) no va a PostgreSQL
    except Exception as e:
        # si el email no se pudo guardar se deshace el usuario: nada de cuentas a medias
        log.error("Registro deshecho: MongoDB no guardó el email (%s)", type(e).__name__)
        borrar_usuario(u["id"])
        if "duplicate key" in str(e).lower():
            raise HTTPException(409, "Ya hay una cuenta con ese email.")
        raise HTTPException(503, "No se pudo completar el registro. Inténtalo de nuevo en unos minutos.")
    log.info("Registro: usuario %s", u["id"])
    return {"access_token": crear_token(u["id"]), "token_type": "bearer", "user": usuario_publico(u)}


@router.post("/auth/login")
def login(datos: Login, request: Request):
    alias = datos.alias.strip().lower()
    ip = request.client.host if request.client else "?"
    espera = max(limite_login.segundos_bloqueado(alias), limite_ip.segundos_bloqueado(ip))
    if espera:
        minutos = max(1, round(espera / 60))
        raise HTTPException(429, f"Demasiados intentos fallidos. Vuelve a intentarlo en {minutos} min.",
                            headers={"Retry-After": str(espera)})
    u = db.fila("SELECT id, alias, role, active, created_at, password_hash FROM users WHERE lower(alias) = %s",
                (alias,))
    if not u or not password_ok(datos.password, u["password_hash"]):
        limite_login.fallo(alias)
        limite_ip.fallo(ip)
        log.info("Login fallido")     # sin alias ni IP en el log: no son necesarios para operar
        raise HTTPException(401, "Alias o contraseña incorrectos.")
    if not u["active"]:
        raise HTTPException(403, "Esta cuenta está desactivada. Contacta con el administrador.")
    limite_login.acierto(alias)
    return {"access_token": crear_token(u["id"]), "token_type": "bearer", "user": usuario_publico(u)}


@router.get("/auth/yo")
def yo(user=Depends(get_user)):
    return usuario_publico(user)


@router.delete("/auth/yo", status_code=204)
def borrar_cuenta(user=Depends(get_user)):
    borrar_usuario(user["id"])
    return Response(status_code=204)


def borrar_usuario(user_id):
    with db.transaccion() as c:
        for tabla in ("ratings", "dismissals", "recommendations", "user_genre", "user_list"):
            c.execute(f"DELETE FROM {tabla} WHERE user_id = %s", (user_id,))
        c.execute("DELETE FROM users WHERE id = %s", (user_id,))
    mongo.borrar_email(user_id)


@router.put("/usuarios/yo/generos")
def guardar_generos(datos: Generos, user=Depends(get_user)):
    ids = list(dict.fromkeys(datos.genre_ids))
    validos = {g["id"] for g in catalogo.generos}
    if len(ids) > 3 or any(g not in validos for g in ids):
        raise HTTPException(422, "Elige entre 0 y 3 géneros de la lista.")
    with db.transaccion() as c:
        c.execute("DELETE FROM user_genre WHERE user_id = %s", (user["id"],))
        for g in ids:
            c.execute("INSERT INTO user_genre (user_id, genre_id) VALUES (%s, %s)", (user["id"], g))
    return usuario_publico(user)
