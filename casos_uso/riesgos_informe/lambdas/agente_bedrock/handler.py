import os
from pathlib import Path
from shared.bedrock_adapter.converse_client import invocar_agente_riesgos

BASE_DIR = Path(__file__).resolve().parents[2]
SYSTEM_PROMPT_PATH = str(BASE_DIR / "prompts" / "system_v1.md")
KB_PATH = str(BASE_DIR / "knowledge_base" / "metodologia_riesgos.md")


def lambda_handler(event: dict, context=None) -> dict:
    """
    Punto de entrada invocado por AWS Step Functions.
    Espera:
    {
        "metadatos_solicitud": { ... },
        "datos_fuente": { "clientes": [...], "proveedores": [...], "empleados": [...] }
    }
    """
    metadatos = event.get("metadatos_solicitud", {})
    datos_fuente = event.get("datos_fuente", {})

    return invocar_agente_riesgos(
        datos_fuente=datos_fuente,
        metadatos_solicitud=metadatos,
        system_prompt_path=SYSTEM_PROMPT_PATH,
        kb_path=KB_PATH,
    )