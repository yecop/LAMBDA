import json
import sqlite3
import sys
from pathlib import Path

# Permitir importar los módulos del repositorio
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "casos_uso" / "riesgos_informe" / "lambdas" / "consultas_datos"))

from casos_uso.riesgos_informe.lambdas.consultas_datos.handler import (
    _sha256_salt_local,
    lambda_handler as lambda_consultas,
)
from shared.bedrock_adapter.converse_client import invocar_agente_riesgos
from casos_uso.riesgos_informe.lambdas.validador_determinista.handler import (
    lambda_handler as lambda_validador,
)
from casos_uso.riesgos_informe.lambdas.render_pdf.handler import (
    lambda_handler as lambda_render,
)


def correr_pipeline_completo():
    # 0. Obtener una empresa y año reales de la muestra local para la prueba
    conn = sqlite3.connect("sql/seniales_local.db")
    conn.create_function("SHA256_SALT", 1, _sha256_salt_local)
    muestra = conn.execute(
        "SELECT empresa_hash, ano FROM vw_alertas_clientes_anon LIMIT 1;"
    ).fetchone()
    conn.close()

    solicitud = {
        "empresa_hash": muestra[0],
        "ano": muestra[1],
        "mes_inicio": 1,
        "mes_fin": 12,
        "enfoque": "clientes",
    }
    print("1. [INICIO] Solicitud recibida:", json.dumps(solicitud))

    # 2. Paso 1 Step Functions: Consulta determinista a vista anonimizada
    resp_bd = lambda_consultas(
        {
            "query_name": "resumen_riesgo_clientes",
            "params": {
                "empresa_hash": solicitud["empresa_hash"],
                "ano": solicitud["ano"],
                "mes_inicio": solicitud["mes_inicio"],
                "mes_fin": solicitud["mes_fin"],
                "limit": 50,
            },
        }
    )
    assert resp_bd["statusCode"] == 200, f"Error en consultas: {resp_bd}"
    datos_fuente = resp_bd["datos_fuente_no_confiables"]
    print(f"2. [BD] Consulta exitosa: {len(datos_fuente)} grupos recuperados.")

    # 3. Paso 2 Step Functions: Agente IA (Bedrock Converse API / Mock local)
    informe_ia = invocar_agente_riesgos(
        datos_fuente=datos_fuente,
        metadatos_solicitud=solicitud,
        system_prompt_path="casos_uso/riesgos_informe/prompts/system_v1.md",
        kb_path="casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md",
    )
    print("3. [AGENTE IA] Borrador JSON generado por el modelo.")

    # 4. Paso 3 Step Functions: Validador determinista (JSON Schema + cruce matemático + PII)
    resp_val = lambda_validador(
        {"informe_agente": informe_ia, "datos_fuente": datos_fuente}
    )
    assert resp_val["valido"], f"Rechazado por el validador: {resp_val}"
    print(f"4. [VALIDADOR] Aprobado matemáticamente -> Estado: {resp_val['estado_siguiente']}")

    # 5. Paso 4 Step Functions: Simulación de aprobación humana (WaitForTaskToken)
    print("5. [REVISIÓN HUMANA] Oficial de cumplimiento aprueba el borrador.")

    # 6. Paso 5 Step Functions: Generación determinista de PDF
    resp_pdf = lambda_render(
        {
            "job_id": f"INF-{solicitud['ano']}-E2E",
            "revisor": "Omar (Oficial de Cumplimiento)",
            "informe_validado": resp_val["informe_validado"],
        }
    )
    print("6. [RENDER PDF] Flujo finalizado:", json.dumps(resp_pdf, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    correr_pipeline_completo()