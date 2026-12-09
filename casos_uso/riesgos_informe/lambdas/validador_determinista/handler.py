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


def _calcular_totales_fuente(datos_fuente: list[dict]) -> dict:
    total_registros = sum(int(r.get("total_registros", 0)) for r in datos_fuente)
    total_alertas = sum(int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0))) for r in datos_fuente)
    monto_total = round(sum(float(r.get("monto_total", r.get("valor_total", 0.0))) for r in datos_fuente), 2)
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
    datos_fuente = event.get("datos_fuente", [])
    errores = []

    # 1. Validación estructural contra JSON Schema
    schema = _load_schema()
    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(informe), key=str):
        ruta = ".".join(str(p) for p in err.path) or "raiz"
        errores.append(f"[Esquema - {ruta}]: {err.message}")

    if errores:
        return {"statusCode": 422, "valido": False, "errores": errores}

    # 2. Reconciliación matemática contra los datos fuente de la BD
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


if __name__ == "__main__":
    datos_reales_prueba = [
        {"nivel_riesgo": "Moderado", "total_registros": 20, "total_alertas_extremas": 28, "monto_total": 231794482.0},
        {"nivel_riesgo": "Aceptable", "total_registros": 244, "total_alertas_extremas": 185, "monto_total": 3321301115.0},
        {"nivel_riesgo": "Bajo", "total_registros": 275, "total_alertas_extremas": 14, "monto_total": 1408380330.0},
    ]

    informe_ok = {
        "metadatos": {
            "empresa_hash": "2ab1b2ef9994fac2e1a32461a8c448fbd48b860cf4dac357253712ed62d43f90",
            "ano": 2026,
            "mes_inicio": 1,
            "mes_fin": 12,
            "enfoque": "clientes"
        },
        "resumen_ejecutivo": (
            "Durante el periodo analizado de 2026 para la entidad evaluada, se procesaron 539 registros "
            "transaccionales que generaron un total de 227 alertas extremas sobre un monto consolidado de "
            "$4.961.475.927 COP. El perfil de riesgo global se ubica en nivel Moderado debido a la concentración "
            "de alertas en operaciones clasificadas bajo seguimiento prioritario."
        ),
        "indicadores_consolidados": {
            "total_registros_evaluados": 539,
            "total_alertas_extremas": 227,
            "monto_total_evaluado": 4961475927.0,
            "calificacion_global_riesgo": "Moderado"
        },
        "hallazgos_por_categoria": [
            {
                "categoria": "Operaciones de Riesgo Moderado",
                "nivel_riesgo": "Moderado",
                "cantidad_alertas": 28,
                "monto_asociado": 231794482.0,
                "analisis": "Se identificaron 20 registros en nivel moderado con 28 alertas extremas acumuladas que requieren monitoreo continuo."
            }
        ],
        "recomendaciones_junta": [
            "Reforzar la debida diligencia intensificada sobre las contrapartes ubicadas en el segmento de riesgo moderado."
        ]
    }

    print("=== PRUEBA 1: INFORME VÁLIDO ===")
    print(json.dumps(lambda_handler({"informe_agente": informe_ok, "datos_fuente": datos_reales_prueba}), indent=2, ensure_ascii=False))

    informe_alterado = json.loads(json.dumps(informe_ok))
    informe_alterado["indicadores_consolidados"]["monto_total_evaluado"] = 999999999.0

    print("\n=== PRUEBA 2: BLOQUEO POR CIFRA ALTERADA ===")
    print(json.dumps(lambda_handler({"informe_agente": informe_alterado, "datos_fuente": datos_reales_prueba}), indent=2, ensure_ascii=False))