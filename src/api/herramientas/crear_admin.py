"""
Crea un usuario administrador (o convierte en admin uno que ya existe).

    # dentro de Docker
    docker compose -f environment/docker-compose.yml -f environment/docker-compose.local.yml \\
        exec api python herramientas/crear_admin.py --alias admin
    # pide la contraseña sin mostrarla; también se puede pasar en la variable ADMIN_PASSWORD

Si el alias ya existe, solo le cambia el rol a admin (no toca su contraseña).
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # la carpeta api/

import db  # noqa: E402
from rutas.auth import ALIAS  # noqa: E402
from seguridad import clave_valida, hash_password  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Crear o promover un administrador de CineStart")
    ap.add_argument("--alias", required=True)
    a = ap.parse_args()
    alias = a.alias.strip()
    if not ALIAS.match(alias):
        raise SystemExit("Alias no válido: 3-30 caracteres (letras, números, punto, guion o guion bajo).")
    db.abrir()
    try:
        existe = db.fila("SELECT id FROM users WHERE lower(alias) = lower(%s)", (alias,))
        if existe:
            db.ejecutar("UPDATE users SET role = 'admin', active = true WHERE id = %s", (existe["id"],))
            print(f"«{alias}» ya existía: ahora es administrador. Cierra sesión y vuelve a entrar.")
            return
        clave = os.getenv("ADMIN_PASSWORD") or getpass.getpass(f"Contraseña para «{alias}»: ")
        if (motivo := clave_valida(clave)):
            raise SystemExit(motivo)
        with db.transaccion() as c:
            uid = db.siguientes_ids(c, "users")[0]
            c.execute("INSERT INTO users (id, alias, password_hash, role, active, created_at) "
                      "VALUES (%s, %s, %s, 'admin', true, %s)", (uid, alias, hash_password(clave), db.ahora()))
        print(f"Administrador «{alias}» creado. Entra en la web y abre /admin.")
    finally:
        db.cerrar()


if __name__ == "__main__":
    main()
