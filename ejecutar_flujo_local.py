import json
import sqlite3
import sys
from pathlib import Path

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

MAPA_CONSULTAS_ENFOQUE = {
    "clientes": [("clientes", "resumen_riesgo_clientes")],
    "proveedores": [("proveedores", "resumen_riesgo_proveedores")],
    "empleados": [("empleados", "resumen_alertas_empleados")],
    "integral": [
        ("clientes", "resumen_riesgo_clientes"),
        ("proveedores", "resumen_riesgo_proveedores"),
        ("empleados", "resumen_alertas_empleados"),
    ],
}


def correr_pipeline_integral(enfoque: str = "integral"):
    # 0. Buscar una empresa y año reales presentes en la base de datos local
    conn = sqlite3.connect("sql/seniales_local.db")
    conn.create_function("SHA256_SALT", 1, _sha256_salt_local)
    muestra = conn.execute(
        """
        SELECT c.empresa_hash, c.ano
        FROM vw_alertas_clientes_anon c
        LIMIT 1;
        """
    ).fetchone()
    conn.close()

    solicitud = {
        "empresa_hash": muestra[0],
        "ano": muestra[1],
        "mes_inicio": 1,
        "mes_fin": 12,
        "enfoque": enfoque,
    }
    print("1. [INICIO] Solicitud recibida:", json.dumps(solicitud))

    # 2. Paso 1: Consultar todas las vistas anonimizadas requeridas por el enfoque
    datos_consolidados = {"clientes": [], "proveedores": [], "empleados": []}
    for dominio, query_name in MAPA_CONSULTAS_ENFOQUE[enfoque]:
        resp_bd = lambda_consultas(
            {
                "query_name": query_name,
                "params": {
                    "empresa_hash": solicitud["empresa_hash"],
                    "ano": solicitud["ano"],
                    "mes_inicio": solicitud["mes_inicio"],
                    "mes_fin": solicitud["mes_fin"],
                    "limit": 50,
                },
            }
        )
        assert resp_bd["statusCode"] == 200, f"Error en consulta {query_name}: {resp_bd}"
        datos_consolidados[dominio] = resp_bd["datos_fuente_no_confiables"]
        print(f"   -> [{dominio.upper()}] {len(datos_consolidados[dominio])} grupos recuperados.")

    # 3. Paso 2: Agente IA (Bedrock Converse API / Mock local)
    informe_ia = invocar_agente_riesgos(
        datos_fuente=datos_consolidados,
        metadatos_solicitud=solicitud,
        system_prompt_path="casos_uso/riesgos_informe/prompts/system_v1.md",
        kb_path="casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md",
    )
    print("3. [AGENTE IA] Borrador JSON integral generado.")

    # 4. Paso 3: Validador determinista multi-fuente
    resp_val = lambda_validador(
        {"informe_agente": informe_ia, "datos_fuente": datos_consolidados}
    )
    assert resp_val["valido"], f"Rechazado por el validador: {resp_val}"
    print(f"4. [VALIDADOR] Cruce matemático multi-fuente aprobado -> {resp_val['estado_siguiente']}")

    # 5. Paso 4: Aprobación humana simulada
    print("5. [REVISIÓN HUMANA] Oficial de cumplimiento aprueba el informe integral.")

    # 6. Paso 5: Renderizado final PDF
    resp_pdf = lambda_render(
        {
            "job_id": f"INF-{solicitud['ano']}-{enfoque.upper()}",
            "revisor": "Martin (Oficial de Cumplimiento)",
            "informe_validado": resp_val["informe_validado"],
        }
    )
    print("6. [RENDER PDF] Flujo finalizado:", json.dumps(resp_pdf, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    correr_pipeline_integral(enfoque="integral")