import copy
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "casos_uso" / "riesgos_informe" / "lambdas" / "consultas_datos"))

from casos_uso.riesgos_informe.lambdas.consultas_datos.handler import (
    _sha256_salt_local,
    lambda_handler as lambda_consultas,
)
from casos_uso.riesgos_informe.lambdas.validador_determinista.handler import (
    lambda_handler as lambda_validador,
)
from shared.bedrock_adapter.converse_client import invocar_agente_riesgos
from shared.bedrock_adapter.token_optimizer import optimizar_payload_para_llm

HASH_DUMMY = "a" * 64


def test_01_bloqueo_sql_libre():
    resp = lambda_consultas({"query_name": "DROP TABLE clientes", "params": {}})
    assert resp["statusCode"] == 400
    assert "no autorizada" in resp["error"].lower()


def test_02_validacion_parametros_invalidos():
    resp_hash = lambda_consultas(
        {
            "query_name": "resumen_riesgo_clientes",
            "params": {"empresa_hash": "123-no-es-sha256", "ano": 2026, "mes_inicio": 1, "mes_fin": 12},
        }
    )
    assert resp_hash["statusCode"] == 400

    resp_mes = lambda_consultas(
        {
            "query_name": "resumen_riesgo_clientes",
            "params": {"empresa_hash": HASH_DUMMY, "ano": 2026, "mes_inicio": 10, "mes_fin": 3},
        }
    )
    assert resp_mes["statusCode"] == 400


def test_03_escenario_volumen_cero():
    solicitud = {
        "empresa_hash": HASH_DUMMY,
        "ano": 2030,
        "mes_inicio": 1,
        "mes_fin": 12,
        "enfoque": "integral",
    }
    datos_vacios = {"clientes": [], "proveedores": [], "empleados": []}
    borrador = invocar_agente_riesgos(
        datos_fuente=datos_vacios,
        metadatos_solicitud=solicitud,
        system_prompt_path="casos_uso/riesgos_informe/prompts/system_v1.md",
        kb_path="casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md",
    )
    val = lambda_validador({"informe_agente": borrador, "datos_fuente": datos_vacios})
    assert val["valido"] is True
    assert val["informe_validado"]["indicadores_consolidados"]["total_registros_evaluados"] == 0


def test_04_datos_reales_tres_vistas_anonimizadas():
    conn = sqlite3.connect("sql/seniales_local.db")
    conn.create_function("SHA256_SALT", 1, _sha256_salt_local)
    muestras = {}
    for vista in ("vw_alertas_clientes_anon", "vw_alertas_proveedores_anon", "vw_alertas_empleados_anon"):
        muestras[vista] = conn.execute(f"SELECT empresa_hash, ano FROM {vista} LIMIT 1;").fetchone()
    conn.close()

    mapa = [
        ("vw_alertas_clientes_anon", "resumen_riesgo_clientes"),
        ("vw_alertas_proveedores_anon", "resumen_riesgo_proveedores"),
        ("vw_alertas_empleados_anon", "resumen_alertas_empleados"),
    ]
    for vista, query_name in mapa:
        emp_hash, ano = muestras[vista]
        resp = lambda_consultas(
            {
                "query_name": query_name,
                "params": {"empresa_hash": emp_hash, "ano": ano, "mes_inicio": 1, "mes_fin": 12},
            }
        )
        assert resp["statusCode"] == 200
        assert resp["total_registros"] > 0


def test_05_bloqueo_alucinacion_matematica():
    datos = {"clientes": [{"nivel_riesgo": "Alto", "total_registros": 10, "total_alertas_extremas": 5, "monto_total": 100000.0}]}
    solicitud = {"empresa_hash": HASH_DUMMY, "ano": 2026, "mes_inicio": 1, "mes_fin": 6, "enfoque": "clientes"}
    borrador = invocar_agente_riesgos(
        datos_fuente=datos,
        metadatos_solicitud=solicitud,
        system_prompt_path="casos_uso/riesgos_informe/prompts/system_v1.md",
        kb_path="casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md",
    )
    alterado = copy.deepcopy(borrador)
    alterado["indicadores_consolidados"]["monto_total_evaluado"] = 999999.0

    val = lambda_validador({"informe_agente": alterado, "datos_fuente": datos})
    assert val["valido"] is False
    assert val["estado_siguiente"] == "RECHAZADO_VALIDACION"


def test_06_bloqueo_fuga_pii():
    datos = {"clientes": [{"nivel_riesgo": "Bajo", "total_registros": 5, "total_alertas_extremas": 0, "monto_total": 50000.0}]}
    solicitud = {"empresa_hash": HASH_DUMMY, "ano": 2026, "mes_inicio": 1, "mes_fin": 6, "enfoque": "clientes"}
    borrador = invocar_agente_riesgos(
        datos_fuente=datos,
        metadatos_solicitud=solicitud,
        system_prompt_path="casos_uso/riesgos_informe/prompts/system_v1.md",
        kb_path="casos_uso/riesgos_informe/knowledge_base/metodologia_riesgos.md",
    )
    con_pii = copy.deepcopy(borrador)
    con_pii["resumen_ejecutivo"] += " Contacto directo del cliente: CC 1020304050."

    val = lambda_validador({"informe_agente": con_pii, "datos_fuente": datos})
    assert val["valido"] is False
    assert any("PII" in e for e in val["errores"])


def test_07_optimizador_tokens_reduce_consumo():
    fuentes_grandes = {
        "clientes": [
            {
                "empresa_hash": HASH_DUMMY,
                "ano": 2026,
                "num_mes": m,
                "nivel_riesgo": "Moderado",
                "total_registros": 50,
                "total_alertas_extremas": 10,
                "monto_total": 5000000.0,
            }
            for m in range(1, 13)
        ],
        "proveedores": [],
        "empleados": [],
    }
    optimizado, metricas = optimizar_payload_para_llm(fuentes_grandes, max_filas_por_dominio=10)
    assert len(optimizado["clientes"]) == 10
    assert "empresa_hash" not in optimizado["clientes"][0]
    assert metricas["ahorro_porcentaje"] > 30.0