import os
import re
import sqlite3

sql_path = "sql/01_init_dump.sql"
db_path = "sql/seniales_local.db"

if os.path.exists(db_path):
    os.remove(db_path)

with open(sql_path, "r", encoding="utf-8", errors="ignore") as f:
    sql_text = f.read().replace("\r\n", "\n")

sql_text = re.sub(r"/\*!.*?\*/;", "", sql_text, flags=re.DOTALL)
sql_text = sql_text.replace("`tmp_clientes_20k`", "`clientes`")
sql_text = sql_text.replace("`tmp_proveedores_20k`", "`proveedores`")
sql_text = sql_text.replace("`tmp_empleados_20k`", "`empleados`")

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# 1. Extraer y crear explícitamente las 3 tablas sin depender de saltos de línea
create_blocks = re.findall(r"CREATE TABLE\s+`(?:clientes|proveedores|empleados)`\s*\(.*?\)\s*ENGINE=[^;]+;", sql_text, flags=re.DOTALL | re.IGNORECASE)

for stmt in create_blocks:
    stmt = re.sub(r"\)\s*ENGINE=.*?;", ")", stmt, flags=re.DOTALL | re.IGNORECASE)
    stmt = re.sub(r"\s+CHARACTER SET\s+\w+", "", stmt, flags=re.IGNORECASE)
    stmt = re.sub(r"\s+COLLATE\s+[\w_]+", "", stmt, flags=re.IGNORECASE)
    stmt = re.sub(r"\bUNSIGNED\b", "", stmt, flags=re.IGNORECASE)
    stmt = re.sub(r"\bAUTO_INCREMENT\b", "", stmt, flags=re.IGNORECASE)
    stmt = re.sub(r"\bON UPDATE CURRENT_TIMESTAMP\b", "", stmt, flags=re.IGNORECASE)
    lines = [
        line for line in stmt.split("\n")
        if not line.strip().upper().startswith(("KEY ", "INDEX ", "UNIQUE KEY ", "CONSTRAINT "))
    ]
    stmt = "\n".join(lines)
    stmt = re.sub(r",\s*\)", "\n)", stmt)

    try:
        cursor.execute(stmt)
    except sqlite3.Error as e:
        print(f"[ERROR CREANDO TABLA]: {e}\n{stmt[:300]}...\n")

# 2. Insertar todos los registros
for raw_stmt in re.split(r";\s*\n", sql_text):
    stmt = raw_stmt.strip()
    if stmt.upper().startswith("INSERT INTO"):
        stmt = stmt.replace("\\'", "''")
        try:
            cursor.execute(stmt)
        except sqlite3.Error as e:
            print(f"[ERROR INSERTANDO]: {e}")

conn.commit()

tablas_creadas = [r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
print("Tablas creadas en SQLite:", tablas_creadas)

for tabla in tablas_creadas:
    cols = [row[1] for row in cursor.execute(f"PRAGMA table_info({tabla});").fetchall()]
    total = cursor.execute(f"SELECT COUNT(*) FROM {tabla};").fetchone()[0]
    print(f"\n--- TABLA: {tabla} ({total} filas) ---")
    print(", ".join(cols))

conn.close()