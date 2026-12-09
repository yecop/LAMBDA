import hashlib
import json
import os
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from queries_registry import ALLOWED_QUERIES

SAFE_HASH_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")


class QueryValidationError(Exception):
    """Error controlado cuando la petición viola las reglas de consulta."""


def _json_serializer(obj):
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Tipo no serializable: {type(obj)}")


def _sha256_salt_local(valor) -> str:
    salt = os.getenv("LOCAL_SALT", "Salt_Desarrollo_Local_2026")
    base = f"{valor or ''}:{salt}".encode("utf-8")
    return hashlib.sha256(base).hexdigest()


def _validate_and_prepare_params(query_name: str, raw_params: dict) -> tuple[str, dict]:
    if query_name not in ALLOWED_QUERIES:
        raise QueryValidationError(f"Consulta no autorizada: '{query_name}'")

    spec = ALLOWED_QUERIES[query_name]
    prepared = {}

    for req in spec["required_params"]:
        if req not in raw_params or raw_params[req] is None:
            raise QueryValidationError(f"Falta parámetro obligatorio: '{req}'")

        val = raw_params[req]
        if req in ("ano", "mes_inicio", "mes_fin"):
            if not isinstance(val, int) or isinstance(val, bool):
                raise QueryValidationError(f"El parámetro '{req}' debe ser entero.")
            prepared[req] = val
        elif req == "empresa_hash":
            val_str = str(val).strip().lower()
            if not SAFE_HASH_PATTERN.match(val_str):
                raise QueryValidationError("El parámetro 'empresa_hash' debe ser un hash SHA-256 válido.")
            prepared[req] = val_str

    if not (1 <= prepared["mes_inicio"] <= prepared["mes_fin"] <= 12):
        raise QueryValidationError("Rango de meses inválido (debe estar entre 1 y 12).")

    requested_limit = raw_params.get("limit", spec["max_limit"])
    if not isinstance(requested_limit, int) or requested_limit <= 0:
        requested_limit = spec["max_limit"]
    prepared["limit"] = min(requested_limit, spec["max_limit"])

    return spec["sql"], prepared


def _execute_local_sqlite(sql: str, params: dict) -> list[dict]:
    db_path = os.getenv("LOCAL_DB_PATH", "sql/seniales_local.db")
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.create_function("SHA256_SALT", 1, _sha256_salt_local)
    try:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def _execute_aws_mysql(sql: str, params: dict) -> list[dict]:
    import boto3
    import pymysql

    secret_arn = os.environ["DB_SECRET_ARN"]
    sm_client = boto3.client("secretsmanager", region_name="us-east-1")
    secret = json.loads(sm_client.get_secret_value(SecretId=secret_arn)["SecretString"])

    # Adaptar placeholders :param de SQLite a %(param)s de PyMySQL e inyectar timeout MySQL 8.0
    mysql_sql = re.sub(r":([a-zA-Z_][a-zA-Z0-9_]*)", r"%(\1)s", sql)
    mysql_sql = mysql_sql.replace("SELECT", "SELECT /*+ MAX_EXECUTION_TIME(5000) */", 1)

    conn = pymysql.connect(
        host=secret["host"],
        port=int(secret.get("port", 3306)),
        user=secret["username"],
        password=secret["password"],
        database=secret["dbname"],
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        read_timeout=6,
        write_timeout=5,
        autocommit=True,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY;")
            cursor.execute(mysql_sql, params)
            return cursor.fetchall()
    finally:
        conn.close()


def lambda_handler(event: dict, context=None) -> dict:
    query_name = event.get("query_name", "")
    raw_params = event.get("params", {})

    try:
        sql, safe_params = _validate_and_prepare_params(query_name, raw_params)
    except QueryValidationError as exc:
        return {"statusCode": 400, "error": str(exc), "registros": []}

    env_mode = os.getenv("ENVIRONMENT", "local")
    try:
        if env_mode == "local":
            rows = _execute_local_sqlite(sql, safe_params)
        else:
            rows = _execute_aws_mysql(sql, safe_params)

        payload = {
            "statusCode": 200,
            "consulta": query_name,
            "total_registros": len(rows),
            "limite_aplicado": safe_params["limit"],
            "datos_fuente_no_confiables": rows,
        }
        return json.loads(json.dumps(payload, default=_json_serializer))
    except Exception as exc:
        return {
            "statusCode": 500,
            "error": f"Error interno ejecutando consulta controlada: {type(exc).__name__}",
            "registros": [],
        }


if __name__ == "__main__":
    # Toma automáticamente una empresa y año reales presentes en tu SQLite local para probar
    conn = sqlite3.connect("sql/seniales_local.db")
    conn.create_function("SHA256_SALT", 1, _sha256_salt_local)
    muestra = conn.execute(
        "SELECT empresa_hash, ano FROM vw_alertas_clientes_anon LIMIT 1;"
    ).fetchone()
    conn.close()

    if muestra:
        evento_valido = {
            "query_name": "resumen_riesgo_clientes",
            "params": {
                "empresa_hash": muestra[0],
                "ano": muestra[1],
                "mes_inicio": 1,
                "mes_fin": 12,
                "limit": 10,
            },
        }
        print("=== PRUEBA 1: CONSULTA AUTORIZADA ===")
        print(json.dumps(lambda_handler(evento_valido), indent=2, ensure_ascii=False))

    evento_inyeccion = {
        "query_name": "SELECT * FROM clientes",
        "params": {},
    }
    print("\n=== PRUEBA 2: BLOQUEO DE SQL LIBRE ===")
    print(json.dumps(lambda_handler(evento_inyeccion), indent=2, ensure_ascii=False))