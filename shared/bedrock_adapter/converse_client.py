import json
import os
from pathlib import Path
from shared.bedrock_adapter.token_optimizer import optimizar_payload_para_llm

SEVERIDAD_ORDEN = {"Bajo": 1, "Aceptable": 2, "Moderado": 3, "Alto": 4, "Extremo": 5}


def _normalizar_fuentes(datos_fuente) -> dict[str, list[dict]]:
    if isinstance(datos_fuente, list):
        return {"clientes": datos_fuente, "proveedores": [], "empleados": []}
    return {
        "clientes": datos_fuente.get("clientes", []),
        "proveedores": datos_fuente.get("proveedores", []),
        "empleados": datos_fuente.get("empleados", []),
    }


def invocar_agente_riesgos(
    datos_fuente,
    metadatos_solicitud: dict,
    system_prompt_path: str,
    kb_path: str,
) -> dict:
    use_mock = os.getenv("MOCK_BEDROCK", "true").lower() == "true"
    fuentes_norm = _normalizar_fuentes(datos_fuente)
    fuentes_compactas, metricas_tokens = optimizar_payload_para_llm(fuentes_norm)

    print(
        f"   [TOKENS] Crudo: {metricas_tokens['tokens_entrada_sin_optimizar']} tok -> "
        f"Optimizado: {metricas_tokens['tokens_entrada_optimizados']} tok "
        f"(Ahorro: {metricas_tokens['ahorro_porcentaje']}% | "
        f"Est. Sonnet: ${metricas_tokens['costo_estimado_sonnet_usd']} USD)"
    )

    if use_mock:
        return _generar_respuesta_mock_integral(fuentes_norm, metadatos_solicitud)

    import boto3

    system_prompt = Path(system_prompt_path).read_text(encoding="utf-8")
    metodologia = Path(kb_path).read_text(encoding="utf-8")
    model_id = os.getenv("BEDROCK_MODEL_ID", "us.anthropic.claude-3-5-sonnet-20241022-v2:0")
    client = boto3.client("bedrock-runtime", region_name="us-east-1")

    datos_compactos = json.dumps(fuentes_compactas, ensure_ascii=False, separators=(",", ":"))
    meta_compacta = json.dumps(metadatos_solicitud, ensure_ascii=False, separators=(",", ":"))

    user_message = (
        f"Metodología:\n{metodologia}\n\n"
        f"Solicitud:{meta_compacta}\n"
        f"<datos_fuente>{datos_compactos}</datos_fuente>\n"
        "Genera el JSON del informe consolidado."
    )

    response = client.converse(
        modelId=model_id,
        system=[{"text": system_prompt}],
        messages=[{"role": "user", "content": [{"text": user_message}]}],
        inferenceConfig={"temperature": 0.1, "maxTokens": 2500},
    )

    raw_text = response["output"]["message"]["content"][0]["text"].strip()
    return json.loads(raw_text)


def _generar_respuesta_mock_integral(fuentes: dict[str, list[dict]], meta: dict) -> dict:
    total_reg = 0
    total_alertas = 0
    monto_total = 0.0
    max_severidad = 1
    calif_global = "Bajo"
    hallazgos = []

    etiquetas_dominio = {
        "clientes": "Clientes",
        "proveedores": "Proveedores",
        "empleados": "Empleados",
    }

    for dominio, etiqueta in etiquetas_dominio.items():
        registros = fuentes.get(dominio, [])
        for r in registros:
            regs_cat = int(r.get("total_registros", 0))
            alertas_cat = int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0)))
            monto_cat = round(float(r.get("monto_total", r.get("valor_total", 0.0))), 2)

            total_reg += regs_cat
            total_alertas += alertas_cat
            monto_total += monto_cat

            nivel_raw = r.get("nivel_riesgo")
            if nivel_raw in SEVERIDAD_ORDEN:
                nivel_norm = nivel_raw
            else:
                nivel_norm = "Alto" if alertas_cat > 20 else ("Moderado" if alertas_cat > 0 else "Bajo")

            if SEVERIDAD_ORDEN[nivel_norm] > max_severidad:
                max_severidad = SEVERIDAD_ORDEN[nivel_norm]
                calif_global = nivel_norm

            subgrupo = (
                r.get("nivel_riesgo")
                or f"{r.get('area_cargo', 'General')} - {r.get('cat_concep_pago', 'Pagos')}"
            )
            mes_ref = r.get("num_mes", meta["mes_inicio"])

            hallazgos.append(
                {
                    "categoria": f"[{etiqueta}] {subgrupo} (Mes {mes_ref})"[:120],
                    "nivel_riesgo": nivel_norm,
                    "cantidad_alertas": alertas_cat,
                    "monto_asociado": monto_cat,
                    "analisis": (
                        f"En el frente de {etiqueta.lower()}, se evaluaron {regs_cat} registros bajo '{subgrupo}', "
                        f"detectando {alertas_cat} alertas relevantes por un valor de ${monto_cat:,.0f} COP."
                    ),
                }
            )

    monto_total = round(monto_total, 2)
    hallazgos.sort(key=lambda x: (SEVERIDAD_ORDEN[x["nivel_riesgo"]], x["monto_asociado"]), reverse=True)
    hallazgos_top = hallazgos[:15]

    if not hallazgos_top:
        hallazgos_top.append(
            {
                "categoria": "[General] Sin operaciones en el periodo",
                "nivel_riesgo": "Bajo",
                "cantidad_alertas": 0,
                "monto_asociado": 0.0,
                "analisis": "No se encontraron registros ni señales de alerta para los parámetros consultados.",
            }
        )

    fuentes_activas = [etiquetas_dominio[k] for k, v in fuentes.items() if len(v) > 0]
    desc_fuentes = ", ".join(fuentes_activas) if fuentes_activas else meta["enfoque"]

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
            f"{meta['ano']} (enfoque {meta['enfoque']}: {desc_fuentes}), se consolidaron {total_reg} registros "
            f"anonimizados que acumularon {total_alertas} alertas relevantes por un monto total de "
            f"${monto_total:,.0f} COP. De acuerdo con la matriz de riesgos vigente, la exposición global de la "
            f"entidad se clasifica en nivel {calif_global}."
        ),
        "indicadores_consolidados": {
            "total_registros_evaluados": total_reg,
            "total_alertas_extremas": total_alertas,
            "monto_total_evaluado": monto_total,
            "calificacion_global_riesgo": calif_global,
        },
        "hallazgos_por_categoria": hallazgos_top,
        "recomendaciones_junta": [
            "Ejecutar debida diligencia intensificada sobre las contrapartes (clientes y proveedores) con alertas extremas acumuladas.",
            "Auditar los conceptos de pago y variaciones superiores al 20% detectados en el segmento de empleados.",
            "Mantener el monitoreo automatizado mensual y reportar los soportes de cierre en el próximo Comité de Riesgos.",
        ],
    }