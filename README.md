\# Plataforma de Agentes IA – Informes de Riesgos y Cumplimiento



Arquitectura desacoplada y determinista para la generación de informes ejecutivos de riesgos (SARLAFT / Ley 1581 de 2012) dirigidos a Junta Directiva.



\## Arquitectura y Controles de Seguridad

1\. \*\*Capa de Datos Anonimizados (`sql/`):\*\* Vistas de solo lectura (`vw\_alertas\_clientes\_anon`, `vw\_alertas\_proveedores\_anon`, `vw\_alertas\_empleados\_anon`) con seudonimización irreversible `SHA-256 + Salt` y eliminación de PII y campos de texto libre.

2\. \*\*Consultas Controladas (`consultas\_datos`):\*\* Catálogo cerrado de consultas parametrizadas (`queries\_registry.py`); bloquea SQL libre y soporta SQLite local o AWS RDS MySQL 8.0 (`ReadOnly`).

3\. \*\*Agente IA y Optimización (`agente\_bedrock` + `token\_optimizer.py`):\*\* Integración con Amazon Bedrock Converse API con delimitación XML anti-\*prompt injection\*, compactación de payload JSON y modo `MOCK\_BEDROCK=true` para pruebas sin costo.

4\. \*\*Validador Determinista (`validador\_determinista`):\*\* Auditoría de esquema (`JSON Schema Draft 2020-12`), reconciliación matemática exacta contra la base de datos y detección de fuga de PII antes de la revisión humana.

5\. \*\*Revisión Humana y Renderizado (`render\_pdf`):\*\* Pausa mediante `Step Functions (.waitForTaskToken)` y generación determinista de PDF ejecutivo en `ReportLab`, almacenado en S3 con cifrado KMS y Object Lock.



\## Comandos de Operación Local

\* \*\*Activar entorno virtual:\*\* `.venv\\Scripts\\activate`

\* \*\*Ejecutar flujo completo de punta a punta:\*\* `python ejecutar\_flujo\_local.py` (genera PDF en `salida\_local/`).

\* \*\*Ejecutar suite de pruebas y auditoría de tokens:\*\* `pytest -v -s`



\## Despliegue en AWS

1\. Ejecutar `sql/02\_vistas\_anonimizadas.sql` en la réplica de lectura RDS reemplazando el \*Salt\* secreto y otorgando `SELECT` únicamente sobre las 3 vistas al usuario `ReadOnly`.

2\. Habilitar acceso a los modelos Anthropic Claude en la consola de Amazon Bedrock (`us-east-1`).

3\. Configurar credenciales AWS CLI y desplegar infraestructura:

&#x20;  ```bash

&#x20;  cd infra/terraform

&#x20;  terraform init

&#x20;  terraform apply -var="ambiente=dev" -var="db\_secret\_arn=<ARN\_SECRETO\_RDS>"

