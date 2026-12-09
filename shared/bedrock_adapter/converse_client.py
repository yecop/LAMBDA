import json
import os
from pathlib import Path


def invocar_agente_riesgos(
    datos_fuente: list[dict],
    metadatos_solicitud: dict,
    system_prompt_path: str,
    kb_path: str,
) -> dict:
    """
    Invoca Amazon Bedrock mediante Converse API (en AWS) o simula la respuesta
    estructurada usando los datos reales (cuando MOCK_BEDROCK=true en local).
    """
    use_mock = os.getenv("MOCK_BEDROCK", "true").lower() == "true"
    system_prompt = Path(system_prompt_path).read_text(encoding="utf-8")
    metodologia = Path(kb_path).read_text(encoding="utf-8")

    if use_mock:
        return _generar_respuesta_mock(datos_fuente, metadatos_solicitud)

    import boto3

    model_id = os.getenv("BEDROCK_MODEL_ID", "us.anthropic.claude-3-5-sonnet-20241022-v2:0")
    client = boto3.client("bedrock-runtime", region_name="us-east-1")

    user_message = (
        f"Metodología aplicable:\n{metodologia}\n\n"
        f"Parámetros de la solicitud:\n{json.dumps(metadatos_solicitud, ensure_ascii=False)}\n\n"
        f"<datos_fuente>\n{json.dumps(datos_fuente, ensure_ascii=False)}\n</datos_fuente>\n\n"
        "Genera el informe ejecutando estricto apego a los totales de <datos_fuente>."
    )

    response = client.converse(
        modelId=model_id,
        system=[{"text": system_prompt}],
        messages=[{"role": "user", "content": [{"text": user_message}]}],
        inferenceConfig={"temperature": 0.1, "maxTokens": 3000},
    )

    raw_text = response["output"]["message"]["content"][0]["text"].strip()
    return json.loads(raw_text)


def _generar_respuesta_mock(datos_fuente: list[dict], meta: dict) -> dict:
    """Construye un informe JSON válido y matemáticamente exacto para pruebas locales."""
    total_reg = sum(int(r.get("total_registros", 0)) for r in datos_fuente)
    total_alertas = sum(int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0))) for r in datos_fuente)
    monto_total = round(sum(float(r.get("monto_total", r.get("valor_total", 0.0))) for r in datos_fuente), 2)

    niveles_presentes = [r.get("nivel_riesgo", "Moderado") for r in datos_fuente]
    if "Extremo" in niveles_presentes:
        calif_global = "Extremo"
    elif "Alto" in niveles_presentes:
        calif_global = "Alto"
    elif "Moderado" in niveles_presentes:
        calif_global = "Moderado"
    else:
        calif_global = "Aceptable"

    hallazgos = []
    for r in datos_fuente:
        nivel = r.get("nivel_riesgo") or r.get("area_cargo") or "General"
        alertas_cat = int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0)))
        monto_cat = round(float(r.get("monto_total", r.get("valor_total", 0.0))), 2)
        regs_cat = int(r.get("total_registros", 0))

        hallazgos.append(
            {
                "categoria": f"Segmento {nivel} (Mes {r.get('num_mes', meta['mes_inicio'])})",
                "nivel_riesgo": nivel if nivel in ("Bajo", "Aceptable", "Moderado", "Alto", "Extremo") else "Moderado",
                "cantidad_alertas": alertas_cat,
                "monto_asociado": monto_cat,
                "analisis": (
                    f"Se analizaron {regs_cat} registros clasificados en nivel {nivel}, acumulando "
                    f"{alertas_cat} alertas relevantes por un monto total de ${monto_cat:,.0f} COP."
                ),
            }
        )

    if not hallazgos:
        hallazgos.append(
            {
                "categoria": "Sin operaciones en el periodo",
                "nivel_riesgo": "Bajo",
                "cantidad_alertas": 0,
                "monto_asociado": 0.0,
                "analisis": "No se registraron movimientos ni señales de alerta para los filtros consultados.",
            }
        )

    return {
        "metadatos": {
            "empresa_hash": meta["empresa_hash"],
            "ano": meta["ano"],
            "mes_inicio": meta["mes_inicio"],
            "mes_fin": meta["mes_fin"],
            "enfoque": meta["enfoque"],
        },
        "resumen_ejecutivo": (
            f"Durante el periodo comprendido entre los meses {meta['mes_inicio']} y {meta['mes_fin']} del año "
            f"{meta['ano']} (enfoque {meta['enfoque']}), se evaluaron {total_reg} registros transaccionales "
            f"anonimizados que generaron {total_alertas} alertas relevantes sobre un monto consolidado de "
            f"${monto_total:,.0f} COP. Con base en la matriz de riesgo vigente, la calificación global de la "
            f"entidad se establece en nivel {calif_global}."
        ),
        "indicadores_consolidados": {
            "total_registros_evaluados": total_reg,
            "total_alertas_extremas": total_alertas,
            "monto_total_evaluado": monto_total,
            "calificacion_global_riesgo": calif_global,
        },
        "hallazgos_por_categoria": hallazgos[:15],
        "recomendaciones_junta": [
            "Priorizar la revisión documental de las alertas concentradas en los segmentos de mayor severidad detectados.",
            "Mantener el monitoreo automatizado sobre variaciones transaccionales superiores al 10% frente al promedio histórico.",
            "Presentar los soportes de cierre y debida diligencia ante el Comité de Riesgos en la próxima sesión ordinaria.",
        ],
    }