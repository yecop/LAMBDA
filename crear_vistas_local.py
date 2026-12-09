import hashlib
import sqlite3

DB_PATH = "sql/seniales_local.db"
LOCAL_SALT = "Salt_Desarrollo_Local_2026"

def sha256_salt(valor) -> str:
    base = f"{valor or ''}:{LOCAL_SALT}".encode("utf-8")
    return hashlib.sha256(base).hexdigest()

conn = sqlite3.connect(DB_PATH)
conn.create_function("SHA256_SALT", 1, sha256_salt)
cursor = conn.cursor()

# 1. Vista Clientes
cursor.execute("""
CREATE VIEW IF NOT EXISTS vw_alertas_clientes_anon AS
SELECT
    SHA256_SALT(id_empresa) AS empresa_hash,
    SHA256_SALT(num_id) AS cliente_hash,
    ano, num_mes, trimestre, tipo_contraparte, tipo_persona,
    ciiu, ciiu_categoria, canal_distribucion, medio_venta, medio_pago,
    pais_estandar, departamento_estandar, region_completa, categoria_jurisdicciones,
    nivel_riesgo, puntaje_riesgo_total, conteo_alto_extremo,
    categoria_riesgo_pais, categoria_riesgo_ciiu, categoria_riesgo_tipo_persona,
    categoria_riesgo_montos, categoria_riesgo_medio_pago,
    categoria_riesgo_valor_mas_10pct, categoria_riesgo_canal_distribucion,
    categoria_riesgo_medio_venta, val_tx_mas_10_porciento,
    valor_transaccion, valor_acumulado
FROM clientes;
""")

# 2. Vista Proveedores
cursor.execute("""
CREATE VIEW IF NOT EXISTS vw_alertas_proveedores_anon AS
SELECT
    SHA256_SALT(id_empresa) AS empresa_hash,
    SHA256_SALT(no_documento_de_identidad) AS proveedor_hash,
    ano, num_mes, trimestre, tipo_contraparte,
    tipo_de_relacion_contratista_proveedor,
    tipo_persona_natural_juridica_estatal_mixta,
    localizacion_nacional_internacional,
    ciiu, ciiu_categoria, medio_pago,
    pais_estandar, departamento_estandar, region_completa, categoria_jurisdicciones,
    nivel_riesgo, puntaje_riesgo_total, conteo_alto_extremo,
    categoria_riesgo_pais, categoria_riesgo_ciiu, categoria_riesgo_tipo_persona,
    categoria_riesgo_montos, categoria_riesgo_medio_pago,
    categoria_riesgo_valor_mas_10pct, categoria_riesgo_relacion,
    categoria_riesgo_localizacion, valor_promedio_proveedor_mas_10_pct,
    valor_transaccion
FROM proveedores;
""")

# 3. Vista Empleados
cursor.execute("""
CREATE VIEW IF NOT EXISTS vw_alertas_empleados_anon AS
SELECT
    SHA256_SALT(id_empresa) AS empresa_hash,
    SHA256_SALT(id_empleado) AS empleado_hash,
    ano, num_mes, tipo_contraparte, area_cargo, cargo,
    cat_concep_pago, concepto_pago,
    pais_estandar, departamento_estandar, region_completa, categoria_jurisdicciones,
    conteo_alto, tx_hist_mas_20pct, criterio_sueldo_mas_20pct,
    criterio_viaticos, criterio_comisiones, criterio_bonificaciones,
    criterio_incentivos, criterio_premios, criterio_prestaciones_sociales,
    criterio_otros_pagos, valor
FROM empleados;
""")

conn.commit()

# Verificar una muestra anonimizada
for vista in ("vw_alertas_clientes_anon", "vw_alertas_proveedores_anon", "vw_alertas_empleados_anon"):
    row = cursor.execute(f"SELECT * FROM {vista} LIMIT 1;").fetchone()
    print(f"[OK] {vista} -> Muestra hash: {row[0][:16]}... | Año: {row[2]} | Mes: {row[3]}")

conn.close()