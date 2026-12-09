import json
import math


def estimar_tokens(texto: str) -> int:
    """Estimación conservadora para modelos Claude/Nova (~3.8 caracteres por token en JSON/español)."""
    return math.ceil(len(texto) / 3.8)


def optimizar_payload_para_llm(
    fuentes_norm: dict[str, list[dict]],
    max_filas_por_dominio: int = 10,
) -> tuple[dict, dict]:
    """
    Compacta los registros devueltos por SQL antes de enviarlos a Bedrock:
    1. Elimina el campo repetitivo 'empresa_hash' de cada fila (ya va en metadatos).
    2. Recorta al Top N filas de mayor alerta/monto por dominio para evitar desbordar maxTokens.
    3. Calcula métricas de ahorro de tokens frente al payload crudo.
    """
    raw_serializado = json.dumps(fuentes_norm, ensure_ascii=False, indent=2)
    tokens_crudos = estimar_tokens(raw_serializado)

    fuentes_optimizadas = {}
    for dominio, filas in fuentes_norm.items():
        if not filas:
            fuentes_optimizadas[dominio] = []
            continue

        filas_ordenadas = sorted(
            filas,
            key=lambda r: (
                int(r.get("total_alertas_extremas", r.get("total_alertas_altas", 0))),
                float(r.get("monto_total", r.get("valor_total", 0.0))),
            ),
            reverse=True,
        )[:max_filas_por_dominio]

        filas_limpias = []
        for f in filas_ordenadas:
            copia = {k: v for k, v in f.items() if k != "empresa_hash" and v is not None}
            filas_limpias.append(copia)

        fuentes_optimizadas[dominio] = filas_limpias

    compacto_serializado = json.dumps(fuentes_optimizadas, ensure_ascii=False, separators=(",", ":"))
    tokens_optimizados = estimar_tokens(compacto_serializado)

    ahorro_pct = (
        round(((tokens_crudos - tokens_optimizados) / tokens_crudos) * 100, 1)
        if tokens_crudos > 0
        else 0.0
    )

    metricas = {
        "tokens_entrada_sin_optimizar": tokens_crudos,
        "tokens_entrada_optimizados": tokens_optimizados,
        "ahorro_porcentaje": ahorro_pct,
        # Referencia Claude 3.5 Sonnet (~$3.00 / 1M tokens entrada) vs Haiku (~$0.80 / 1M tokens)
        "costo_estimado_sonnet_usd": round((tokens_optimizados / 1_000_000) * 3.0, 6),
        "costo_estimado_haiku_usd": round((tokens_optimizados / 1_000_000) * 0.8, 6),
    }
    return fuentes_optimizadas, metricas