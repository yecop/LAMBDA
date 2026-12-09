import json
import os
from datetime import datetime, timezone
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PRIMARY_COLOR = colors.HexColor("#1B365D")
ACCENT_COLOR = colors.HexColor("#2B6CB0")
LIGHT_BG = colors.HexColor("#F4F7FA")
BORDER_COLOR = colors.HexColor("#CBD5E0")


def _fmt_cop(valor: float) -> str:
    return f"${valor:,.0f} COP".replace(",", ".")


def _build_pdf_document(informe: dict, output_path: str, job_id: str, revisor: str) -> None:
    doc = SimpleDocTemplate(
        output_path,
        pagesize=LETTER,
        rightMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=f"Informe de Riesgos - {job_id}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=PRIMARY_COLOR,
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#4A5568"),
        spaceAfter=16,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=PRIMARY_COLOR,
        spaceBefore=14,
        spaceAfter=8,
    )
    body_style = ParagraphStyle(
        "BodyTextCustom",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1A202C"),
        spaceAfter=8,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
    )

    meta = informe["metadatos"]
    ind = informe["indicadores_consolidados"]
    fecha_gen = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    story = []

    # --- PÁGINA 1: ENCABEZADO, METADATOS, RESUMEN E INDICADORES ---
    story.append(Paragraph("INFORME DE GESTIÓN DE RIESGOS Y SEÑALES DE ALERTA", title_style))
    story.append(
        Paragraph(
            f"Presentación Ejecutiva para Junta Directiva · Clasificación: CONFIDENCIAL · Job ID: {job_id}",
            subtitle_style,
        )
    )

    meta_data = [
        ["Entidad Evaluada (Hash):", meta["empresa_hash"][:24] + "..."],
        ["Enfoque del Análisis:", meta["enfoque"].upper()],
        ["Periodo Evaluado:", f"Año {meta['ano']} (Mes {meta['mes_inicio']} a Mes {meta['mes_fin']})"],
        ["Calificación Global:", ind["calificacion_global_riesgo"].upper()],
        ["Estado / Aprobación:", f"APROBADO ({revisor}) · {fecha_gen}"],
    ]
    meta_table = Table(meta_data, colWidths=[2.1 * inch, 4.9 * inch])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("TEXTCOLOR", (0, 0), (0, -1), PRIMARY_COLOR),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 14))

    story.append(Paragraph("1. Resumen Ejecutivo", h2_style))
    story.append(Paragraph(informe["resumen_ejecutivo"], body_style))

    story.append(Paragraph("2. Indicadores Consolidados del Periodo", h2_style))
    kpi_data = [
        ["Métrica Evaluada", "Resultado Verificado"],
        ["Total de Registros Analizados", f"{ind['total_registros_evaluados']:,}".replace(",", ".")],
        ["Total de Alertas Extremas / Altas", f"{ind['total_alertas_extremas']:,}".replace(",", ".")],
        ["Monto Transaccional Evaluado", _fmt_cop(float(ind["monto_total_evaluado"]))],
        ["Nivel de Riesgo Consolidado", ind["calificacion_global_riesgo"]],
    ]
    kpi_table = Table(kpi_data, colWidths=[3.5 * inch, 3.5 * inch])
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi_table)
    story.append(PageBreak())

    # --- PÁGINA 2: HALLAZGOS DETALLADOS POR CATEGORÍA ---
    story.append(Paragraph("3. Detalle de Hallazgos por Categoría de Riesgo", h2_style))
    story.append(
        Paragraph(
            "A continuación se presentan las señales de alerta agrupadas según la matriz de riesgo aplicable:",
            body_style,
        )
    )

    hallazgos_rows = [["Categoría", "Nivel", "Alertas", "Monto Asociado", "Análisis Técnico"]]
    for h in informe["hallazgos_por_categoria"]:
        hallazgos_rows.append(
            [
                Paragraph(h["categoria"], cell_style),
                Paragraph(h["nivel_riesgo"], cell_style),
                str(h["cantidad_alertas"]),
                _fmt_cop(float(h["monto_asociado"])),
                Paragraph(h["analisis"], cell_style),
            ]
        )

    hallazgos_table = Table(
        hallazgos_rows,
        colWidths=[1.4 * inch, 0.8 * inch, 0.65 * inch, 1.35 * inch, 2.8 * inch],
        repeatRows=1,
    )
    hallazgos_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ACCENT_COLOR),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(hallazgos_table)
    story.append(PageBreak())

    # --- PÁGINA 3: RECOMENDACIONES Y TRAZABILIDAD DE AUDITORÍA ---
    story.append(Paragraph("4. Recomendaciones y Plan de Acción para Junta Directiva", h2_style))
    for idx, rec in enumerate(informe["recomendaciones_junta"], start=1):
        story.append(Paragraph(f"<b>{idx}.</b> {rec}", body_style))

    story.append(Spacer(1, 20))
    story.append(Paragraph("5. Control de Calidad, Privacidad y Trazabilidad", h2_style))
    story.append(
        Paragraph(
            "Este documento ha sido generado mediante procesamiento automatizado sobre vistas anonimizadas "
            "(cumplimiento Ley 1581 de 2012), validado determinísticamente contra los registros fuente de "
            "auditoría y aprobado por el oficial de cumplimiento designado antes de su emisión.",
            body_style,
        )
    )

    doc.build(story)


def lambda_handler(event: dict, context=None) -> dict:
    job_id = event.get("job_id", "JOB-LOCAL-001")
    revisor = event.get("revisor", "Oficial de Cumplimiento")
    informe = event["informe_validado"]

    env_mode = os.getenv("ENVIRONMENT", "local")
    tmp_pdf = f"/tmp/{job_id}.pdf" if env_mode != "local" else str(Path("salida_local") / f"{job_id}.pdf")

    _build_pdf_document(informe, tmp_pdf, job_id, revisor)

    if env_mode == "local":
        return {
            "statusCode": 200,
            "estado": "COMPLETADO",
            "archivo_local": str(Path(tmp_pdf).resolve()),
        }

    import boto3
    bucket_final = os.environ["BUCKET_INFORMES_FINALES"]
    kms_key_id = os.environ["KMS_KEY_ID"]
    s3_key = f"riesgos/informe/{job_id}/informe_final.pdf"

    s3 = boto3.client("s3", region_name="us-east-1")
    s3.upload_file(
        tmp_pdf,
        bucket_final,
        s3_key,
        ExtraArgs={
            "ServerSideEncryption": "aws:kms",
            "SSEKMSKeyId": kms_key_id,
            "ContentType": "application/pdf",
        },
    )
    presigned_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket_final, "Key": s3_key},
        ExpiresIn=900,
    )
    return {
        "statusCode": 200,
        "estado": "COMPLETADO",
        "s3_uri": f"s3://{bucket_final}/{s3_key}",
        "download_url": presigned_url,
    }


if __name__ == "__main__":
    informe_ejemplo = {
        "metadatos": {
            "empresa_hash": "2ab1b2ef9994fac2e1a32461a8c448fbd48b860cf4dac357253712ed62d43f90",
            "ano": 2026,
            "mes_inicio": 1,
            "mes_fin": 12,
            "enfoque": "clientes",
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
            "calificacion_global_riesgo": "Moderado",
        },
        "hallazgos_por_categoria": [
            {
                "categoria": "Operaciones de Riesgo Moderado",
                "nivel_riesgo": "Moderado",
                "cantidad_alertas": 28,
                "monto_asociado": 231794482.0,
                "analisis": "Se identificaron 20 registros en nivel moderado con 28 alertas extremas acumuladas que requieren monitoreo continuo.",
            },
            {
                "categoria": "Operaciones de Riesgo Aceptable",
                "nivel_riesgo": "Aceptable",
                "cantidad_alertas": 185,
                "monto_asociado": 3321301115.0,
                "analisis": "244 registros presentaron comportamiento dentro de los umbrales tolerables con alertas puntuales de control.",
            },
            {
                "categoria": "Operaciones de Riesgo Bajo",
                "nivel_riesgo": "Bajo",
                "cantidad_alertas": 14,
                "monto_asociado": 1408380330.0,
                "analisis": "275 registros mostraron exposición baja sin desviaciones materiales frente al histórico.",
            },
        ],
        "recomendaciones_junta": [
            "Reforzar la debida diligencia intensificada sobre las contrapartes ubicadas en el segmento de riesgo moderado.",
            "Mantener el monitoreo automatizado mensual sobre variaciones superiores al 10% frente al promedio histórico transaccional.",
            "Documentar los soportes de cierre de las 28 alertas extremas identificadas en el segmento moderado antes del próximo comité.",
        ],
    }

    res = lambda_handler({"job_id": "INF-2026-001", "revisor": "Omar (Cumplimiento)", "informe_validado": informe_ejemplo})
    print(json.dumps(res, indent=2, ensure_ascii=False))