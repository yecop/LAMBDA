import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.bedrock_adapter.token_optimizer import estimar_tokens, optimizar_payload_para_llm


def simular_escenario_800k(informes_mes_lista: list[int]):
    # 1. Simular el peor escenario tras agrupar 800,000 filas en SQL:
    # 12 meses x 5 niveles de riesgo en clientes, 12x4 en proveedores, 12x5 en empleados = 168 grupos crudos
    hash_dummy = "a" * 64
    fuentes_800k_agrupadas = {
        "clientes": [
            {
                "empresa_hash": hash_dummy,
                "ano": 2026,
                "num_mes": m,
                "nivel_riesgo": niv,
                "total_registros": 2500,
                "total_alertas_extremas": 140,
                "puntaje_promedio": 3.45,
                "monto_total": 450000000.0,
            }
            for m in range(1, 13)
            for niv in ["Extremo", "Alto", "Moderado", "Aceptable", "Bajo"]
        ],
        "proveedores": [
            {
                "empresa_hash": hash_dummy,
                "ano": 2026,
                "num_mes": m,
                "nivel_riesgo": niv,
                "localizacion_nacional_internacional": "Nacional",
                "total_registros": 1800,
                "total_alertas_extremas": 85,
                "puntaje_promedio": 2.90,
                "monto_total": 310000000.0,
            }
            for m in range(1, 13)
            for niv in ["Alto", "Moderado", "Aceptable", "Bajo"]
        ],
        "empleados": [
            {
                "empresa_hash": hash_dummy,
                "ano": 2026,
                "num_mes": m,
                "area_cargo": f"Area_Operativa_{idx}",
                "cat_concep_pago": "Bonificaciones",
                "total_registros": 950,
                "total_alertas_altas": 32,
                "valor_total": 120000000.0,
            }
            for m in range(1, 13)
            for idx in range(1, 6)
        ],
    }

    # 2. Pasar por el optimizador real del proyecto
    _, metricas_datos = optimizar_payload_para_llm(fuentes_800k_agrupadas, max_filas_por_dominio=10)

    # 3. Sumar tokens fijos (System Prompt + Knowledge Base) y tokens estimados de salida JSON
    sys_prompt = Path("casos_uso/riesgos_informe/prompts/system_v1.md").read_text(encoding="utf-8")
    kb_text = Path("casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md").read_text(encoding="utf-8")
    tokens_fijos_entrada = estimar_tokens(sys_prompt + kb_text)

    tokens_entrada_total = tokens_fijos_entrada + metricas_datos["tokens_entrada_optimizados"]
    tokens_salida_estimados = 1100  # Informe ejecutivo completo de 3-4 hojas

    # Tarifas Bedrock us-east-1 (USD por 1M tokens)
    costo_sonnet_1 = ((tokens_entrada_total / 1e6) * 3.0) + ((tokens_salida_estimados / 1e6) * 15.0)
    costo_haiku_1 = ((tokens_entrada_total / 1e6) * 0.80) + ((tokens_salida_estimados / 1e6) * 4.0)
    costo_aws_serverless_1 = 0.00028  # Lambda + Step Functions + SQS + S3

    print("=== SIMULACIÓN DE COSTOS SOBRE BASE DE 800,000 FILAS (PEOR ESCENARIO) ===")
    print(f"Grupos SQL tras agregación: 168 -> Recortados por optimizador: 30 (Ahorro datos: {metricas_datos['ahorro_porcentaje']}%)")
    print(f"Tokens totales por informe integral: {tokens_entrada_total} entrada / {tokens_salida_estimados} salida\n")

    print(f"{'Informes/Mes':<15} | {'Total Sonnet (USD)':<20} | {'Total Haiku (USD)':<20} | {'AWS Serverless (USD)':<20}")
    print("-" * 82)
    for n in informes_mes_lista:
        tot_sonnet = (costo_sonnet_1 + costo_aws_serverless_1) * n
        tot_haiku = (costo_haiku_1 + costo_aws_serverless_1) * n
        tot_infra = costo_aws_serverless_1 * n
        print(f"{n:<15} | ${tot_sonnet:<19.4f} | ${tot_haiku:<19.4f} | ${tot_infra:<19.4f}")


if __name__ == "__main__":
    simular_escenario_800k([10, 50, 100, 500, 1000])