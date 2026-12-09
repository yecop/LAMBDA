import json
import re
from pathlib import Path
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "output.schema.json"

PII_PATTERNS = [
    re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"),  # Emails
    re.compile(r"\b(?:CC|NIT|CE)\.?\s*\d{6,12}\b", re.IGNORECASE),     # Documentos explícitos
]


def _load_schema() -> dict:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _calcular_totales_fuente(datos_fuente) -> dict:
    """Recalcula las sumas exactas soportando una lista o un diccionario multi-fuente."""
    if isinstance(datos_fuente, dict):
        registros_planos = []
        for lista in datos_fuente.values():
            if isinstance(lista, list):
                registros_planos.extend(lista)
    else:
        registros_planos = datos_fuente or []

    total_registros = sum(int(r.get("total_registros", 0)) for r in registros_planos)
    total_alertas = sum(
        int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0)))
        for r in registros_planos
    )
    monto_total = round(
        sum(float(r.get("monto_total", r.get("valor_total", 0.0))) for r in registros_planos),
        2,
    )
    return {
        "total_registros": total_registros,
        "total_alertas": total_alertas,
        "monto_total": monto_total,
    }


def _verificar_fuga_pii(texto_serializado: str) -> list[str]:
    hallazgos_pii = []
    for pattern in PII_PATTERNS:
        if pattern.search(texto_serializado):
            hallazgos_pii.append(f"Posible fuga de PII detectada con patrón: {pattern.pattern}")
    return hallazgos_pii


def lambda_handler(event: dict, context=None) -> dict:
    informe = event.get("informe_agente", {})
    datos_fuente = event.get("datos_fuente", {})
    errores = []

    # 1. Validación estructural contra JSON Schema
    schema = _load_schema()
    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(informe), key=str):
        ruta = ".".join(str(p) for p in err.path) or "raiz"
        errores.append(f"[Esquema - {ruta}]: {err.message}")

    if errores:
        return {"statusCode": 422, "valido": False, "errores": errores}

    # 2. Reconciliación matemática contra las fuentes de BD
    esperado = _calcular_totales_fuente(datos_fuente)
    reportado = informe["indicadores_consolidados"]

    if reportado["total_registros_evaluados"] != esperado["total_registros"]:
        errores.append(
            f"Discrepancia en total_registros_evaluados: agente reportó {reportado['total_registros_evaluados']}, "
            f"BD indica {esperado['total_registros']}."
        )

    if reportado["total_alertas_extremas"] != esperado["total_alertas"]:
        errores.append(
            f"Discrepancia en total_alertas_extremas: agente reportó {reportado['total_alertas_extremas']}, "
            f"BD indica {esperado['total_alertas']}."
        )

    if abs(round(float(reportado["monto_total_evaluado"]), 2) - esperado["monto_total"]) > 0.05:
        errores.append(
            f"Discrepancia en monto_total_evaluado: agente reportó {reportado['monto_total_evaluado']}, "
            f"BD indica {esperado['monto_total']}."
        )

    # 3. Verificación de ausencia de PII en textos generados
    errores.extend(_verificar_fuga_pii(json.dumps(informe, ensure_ascii=False)))

    if errores:
        return {
            "statusCode": 422,
            "valido": False,
            "estado_siguiente": "RECHAZADO_VALIDACION",
            "errores": errores,
        }

    return {
        "statusCode": 200,
        "valido": True,
        "estado_siguiente": "PENDIENTE_REVISION",
        "informe_validado": informe,
    }