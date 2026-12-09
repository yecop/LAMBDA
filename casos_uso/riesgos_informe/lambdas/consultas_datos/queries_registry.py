from typing import Dict, Any

# Catálogo cerrado de consultas permitidas exclusivamente sobre vistas anonimizadas.
# El agente nunca envía SQL; solo invoca el nombre de la consulta y sus parámetros.
ALLOWED_QUERIES: Dict[str, Dict[str, Any]] = {
    "resumen_riesgo_clientes": {
        "sql": """
            SELECT
                empresa_hash,
                ano,
                num_mes,
                nivel_riesgo,
                COUNT(*) AS total_registros,
                SUM(COALESCE(conteo_alto_extremo, 0)) AS total_alertas_extremas,
                ROUND(AVG(COALESCE(puntaje_riesgo_total, 0)), 2) AS puntaje_promedio,
                ROUND(SUM(COALESCE(valor_transaccion, 0)), 2) AS monto_total
            FROM vw_alertas_clientes_anon
            WHERE empresa_hash = :empresa_hash
              AND ano = :ano
              AND num_mes BETWEEN :mes_inicio AND :mes_fin
            GROUP BY empresa_hash, ano, num_mes, nivel_riesgo
            ORDER BY ano ASC, num_mes ASC, puntaje_promedio DESC
            LIMIT :limit
        """,
        "required_params": ["empresa_hash", "ano", "mes_inicio", "mes_fin"],
        "max_limit": 200,
    },
    "top_alertas_clientes": {
        "sql": """
            SELECT
                cliente_hash,
                ano,
                num_mes,
                tipo_persona,
                ciiu_categoria,
                pais_estandar,
                departamento_estandar,
                medio_pago,
                nivel_riesgo,
                puntaje_riesgo_total,
                conteo_alto_extremo,
                valor_transaccion
            FROM vw_alertas_clientes_anon
            WHERE empresa_hash = :empresa_hash
              AND ano = :ano
              AND num_mes BETWEEN :mes_inicio AND :mes_fin
            ORDER BY puntaje_riesgo_total DESC, valor_transaccion DESC
            LIMIT :limit
        """,
        "required_params": ["empresa_hash", "ano", "mes_inicio", "mes_fin"],
        "max_limit": 100,
    },
    "resumen_riesgo_proveedores": {
        "sql": """
            SELECT
                empresa_hash,
                ano,
                num_mes,
                nivel_riesgo,
                localizacion_nacional_internacional,
                COUNT(*) AS total_registros,
                SUM(COALESCE(conteo_alto_extremo, 0)) AS total_alertas_extremas,
                ROUND(AVG(COALESCE(puntaje_riesgo_total, 0)), 2) AS puntaje_promedio,
                ROUND(SUM(COALESCE(valor_transaccion, 0)), 2) AS monto_total
            FROM vw_alertas_proveedores_anon
            WHERE empresa_hash = :empresa_hash
              AND ano = :ano
              AND num_mes BETWEEN :mes_inicio AND :mes_fin
            GROUP BY empresa_hash, ano, num_mes, nivel_riesgo, localizacion_nacional_internacional
            ORDER BY ano ASC, num_mes ASC, puntaje_promedio DESC
            LIMIT :limit
        """,
        "required_params": ["empresa_hash", "ano", "mes_inicio", "mes_fin"],
        "max_limit": 200,
    },
    "resumen_alertas_empleados": {
        "sql": """
            SELECT
                empresa_hash,
                ano,
                num_mes,
                area_cargo,
                cat_concep_pago,
                COUNT(*) AS total_registros,
                SUM(COALESCE(conteo_alto, 0)) AS total_alertas_altas,
                ROUND(SUM(COALESCE(valor, 0)), 2) AS valor_total
            FROM vw_alertas_empleados_anon
            WHERE empresa_hash = :empresa_hash
              AND ano = :ano
              AND num_mes BETWEEN :mes_inicio AND :mes_fin
            GROUP BY empresa_hash, ano, num_mes, area_cargo, cat_concep_pago
            ORDER BY total_alertas_altas DESC, valor_total DESC
            LIMIT :limit
        """,
        "required_params": ["empresa_hash", "ano", "mes_inicio", "mes_fin"],
        "max_limit": 200,
    },
}