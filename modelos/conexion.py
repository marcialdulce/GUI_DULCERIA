import os
import threading
import time
from pathlib import Path
import mysql.connector
from mysql.connector import pooling
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


_POOL = None
_POOL_LOCK = threading.Lock()
_ULTIMO_USO_CNX = {}
_CONEXIONES_CONFIGURADAS = set()
_SEGUNDOS_REVALIDAR = 60

def _cargar_entorno() -> None:
    candidatos = [
        BASE_DIR / "config_movil.env",
        Path.cwd() / "config_movil.env",
        BASE_DIR / ".env",
        Path.cwd() / ".env",
    ]
    for ruta in candidatos:
        try:
            if ruta.is_file():
                load_dotenv(dotenv_path=os.fspath(ruta), override=False)
                break
        except OSError:
            continue


def _resolver_ssl_ca() -> str | None:
    ca_env = (os.getenv("DB_SSL_CA") or "").strip()
    candidatos_ca = []
    if ca_env:
        p_env = Path(ca_env)
        candidatos_ca.append(p_env if p_env.is_absolute() else BASE_DIR / p_env)
        candidatos_ca.append(Path.cwd() / p_env)
    candidatos_ca.extend([
        BASE_DIR / "certs" / "isrgrootx1.pem",
        Path.cwd() / "certs" / "isrgrootx1.pem",
    ])
    for ca_path in candidatos_ca:
        try:
            if ca_path.is_file():
                return os.fspath(ca_path)
        except OSError:
            continue
    return None


def _construir_config() -> dict:
    host = (os.getenv("DB_HOST") or "").strip()
    port_raw = (os.getenv("DB_PORT") or "4000").strip()
    user = (os.getenv("DB_USER") or "").strip()
    password = os.getenv("DB_PASSWORD") or ""
    database = (os.getenv("DB_NAME") or "").strip()

    try:
        port = int(port_raw)
    except ValueError:
        port = 4000

    config = {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "connection_timeout": 10,
    }

    ssl_ca = _resolver_ssl_ca()
    if ssl_ca:
        config["ssl_ca"] = ssl_ca
        config["ssl_verify_cert"] = True

    return config


_cargar_entorno()


def _obtener_pool():
    global _POOL
    if _POOL is not None:
        return _POOL
    with _POOL_LOCK:
        if _POOL is None:
            config = _construir_config()
            _POOL = pooling.MySQLConnectionPool(
                pool_name="pool_dulceria",
                pool_size=5,
                pool_reset_session=False,
                **config,
            )
    return _POOL


def _configurar_sesion(conn, cid):
    if cid in _CONEXIONES_CONFIGURADAS:
        return
    cur = None
    try:
        cur = conn.cursor()
        cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
        cur.execute("SET SESSION time_zone = '-06:00'")
        conn.commit()
        _CONEXIONES_CONFIGURADAS.add(cid)
    except Exception:
        pass
    finally:
        if cur:
            try:
                cur.close()
            except Exception:
                pass


def conectar_bd():
    try:
        pool = _obtener_pool()
        conn = pool.get_connection()
        cnx_interno = getattr(conn, "_cnx", conn)
        cid = id(cnx_interno)
        ahora = time.monotonic()

        if (ahora - _ULTIMO_USO_CNX.get(cid, 0.0)) > _SEGUNDOS_REVALIDAR:
            try:
                conn.ping(reconnect=True, attempts=1, delay=0)
            except Exception:
                _CONEXIONES_CONFIGURADAS.discard(cid)
                try:
                    conn.close()
                except Exception:
                    pass
                conn = mysql.connector.connect(**_construir_config())
                cid = id(getattr(conn, "_cnx", conn))

        if getattr(conn, "in_transaction", False):
            try:
                conn.rollback()
            except Exception:
                pass

        _configurar_sesion(conn, cid)
        _ULTIMO_USO_CNX[cid] = ahora
        return conn
    except Exception:
        conn = mysql.connector.connect(**_construir_config())
        _configurar_sesion(conn, id(conn))
        return conn
        

def obtener_conexion():
    return conectar_bd()