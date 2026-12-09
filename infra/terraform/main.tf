terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = "us-east-1"

  default_tags {
    tags = {
      Proyecto      = "plataforma-agentes-ia"
      CasoUso       = "riesgos-informe"
      Ambiente      = var.ambiente
      Clasificacion = "Confidencial-Anonimizado"
      Normativa     = "Ley-1581-2012"
    }
  }
}

variable "ambiente" {
  type    = string
  default = "dev"
}

variable "permission_boundary_arn" {
  description = "ARN del Permission Boundary corporativo para roles de carga de trabajo"
  type        = string
  default     = ""
}

variable "db_secret_arn" {
  description = "ARN del secreto en AWS Secrets Manager con credenciales de réplica RDS ReadOnly"
  type        = string
  default     = "arn:aws:secretsmanager:us-east-1:000000000000:secret:rds-riesgos-readonly"
}

variable "subnet_ids" {
  description = "Subredes privadas para ejecutar Lambdas con acceso a RDS y VPC Endpoints"
  type        = list(string)
  default     = []
}

variable "security_group_ids" {
  description = "Security Groups de salida restringida para Lambdas"
  type        = list(string)
  default     = []
}

# 1. Llave KMS dedicada para cifrado de informes, colas y trazabilidad
resource "aws_kms_key" "riesgos_kms" {
  description             = "KMS Key para cifrado de informes de riesgos y trazabilidad"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

# 2. Bucket S3 inmutable (Object Lock) para informes finales aprobados
resource "aws_s3_bucket" "informes_finales" {
  bucket              = "nuptum-riesgos-informes-${var.ambiente}"
  object_lock_enabled = true
}

resource "aws_s3_bucket_public_access_block" "informes_block" {
  bucket                  = aws_s3_bucket.informes_finales.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "informes_sse" {
  bucket = aws_s3_bucket.informes_finales.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.riesgos_kms.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

# 3. Cola SQS para revisión humana (WaitForTaskToken)
resource "aws_sqs_queue" "revision_humana" {
  name                      = "riesgos-informe-revision-${var.ambiente}"
  kms_master_key_id         = aws_kms_key.riesgos_kms.id
  message_retention_seconds = 172800
}

# 4. Rol IAM y políticas de mínimo privilegio para Lambdas
resource "aws_iam_role" "lambda_exec_role" {
  name                 = "role-lambda-riesgos-${var.ambiente}"
  permissions_boundary = var.permission_boundary_arn != "" ? var.permission_boundary_arn : null

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_vpc_logs" {
  role       = aws_iam_role.lambda_exec_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

resource "aws_iam_role_policy" "lambda_least_privilege" {
  name = "policy-lambda-riesgos-${var.ambiente}"
  role = aws_iam_role.lambda_exec_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-*"
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = var.db_secret_arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject"]
        Resource = "${aws_s3_bucket.informes_finales.arn}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
        Resource = aws_kms_key.riesgos_kms.arn
      }
    ]
  })
}

# 5. Empaquetado automático del código fuente para AWS Lambda
data "archive_file" "repo_bundle" {
  type        = "zip"
  source_dir  = "${path.module}/../.."
  output_path = "${path.module}/build/plataforma_agentes.zip"
  excludes    = [".venv", ".git", ".pytest_cache", "sql", "salida_local", "infra", "tests"]
}

# 6. Definición de las 4 Funciones Lambda
resource "aws_lambda_function" "consultas_datos" {
  function_name    = "riesgos-consultas-datos-${var.ambiente}"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "casos_uso.riesgos_informe.lambdas.consultas_datos.handler.lambda_handler"
  runtime          = "python3.12"
  filename         = data.archive_file.repo_bundle.output_path
  source_code_hash = data.archive_file.repo_bundle.output_base64sha256
  timeout          = 15
  memory_size      = 256

  dynamic "vpc_config" {
    for_each = length(var.subnet_ids) > 0 ? [1] : []
    content {
      subnet_ids         = var.subnet_ids
      security_group_ids = var.security_group_ids
    }
  }

  environment {
    variables = {
      ENVIRONMENT   = "aws"
      DB_SECRET_ARN = var.db_secret_arn
    }
  }
}

resource "aws_lambda_function" "agente_bedrock" {
  function_name    = "riesgos-agente-bedrock-${var.ambiente}"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "casos_uso.riesgos_informe.lambdas.agente_bedrock.handler.lambda_handler"
  runtime          = "python3.12"
  filename         = data.archive_file.repo_bundle.output_path
  source_code_hash = data.archive_file.repo_bundle.output_base64sha256
  timeout          = 45
  memory_size      = 512

  environment {
    variables = {
      MOCK_BEDROCK     = "false"
      BEDROCK_MODEL_ID = "us.anthropic.claude-3-5-sonnet-20241022-v2:0"
    }
  }
}

resource "aws_lambda_function" "validador_determinista" {
  function_name    = "riesgos-validador-determinista-${var.ambiente}"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "casos_uso.riesgos_informe.lambdas.validador_determinista.handler.lambda_handler"
  runtime          = "python3.12"
  filename         = data.archive_file.repo_bundle.output_path
  source_code_hash = data.archive_file.repo_bundle.output_base64sha256
  timeout          = 10
  memory_size      = 256
}

resource "aws_lambda_function" "render_pdf" {
  function_name    = "riesgos-render-pdf-${var.ambiente}"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "casos_uso.riesgos_informe.lambdas.render_pdf.handler.lambda_handler"
  runtime          = "python3.12"
  filename         = data.archive_file.repo_bundle.output_path
  source_code_hash = data.archive_file.repo_bundle.output_base64sha256
  timeout          = 20
  memory_size      = 512

  environment {
    variables = {
      ENVIRONMENT             = "aws"
      BUCKET_INFORMES_FINALES = aws_s3_bucket.informes_finales.id
      KMS_KEY_ID              = aws_kms_key.riesgos_kms.arn
    }
  }
}

# 7. Rol y Máquina de Estados de AWS Step Functions
resource "aws_iam_role" "sfn_role" {
  name                 = "role-sfn-riesgos-${var.ambiente}"
  permissions_boundary = var.permission_boundary_arn != "" ? var.permission_boundary_arn : null

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "states.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "sfn_policy" {
  name = "policy-sfn-riesgos-${var.ambiente}"
  role = aws_iam_role.sfn_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["lambda:InvokeFunction"]
        Resource = [
          aws_lambda_function.consultas_datos.arn,
          aws_lambda_function.agente_bedrock.arn,
          aws_lambda_function.validador_determinista.arn,
          aws_lambda_function.render_pdf.arn
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = aws_sqs_queue.revision_humana.arn
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
        Resource = aws_kms_key.riesgos_kms.arn
      }
    ]
  })
}

resource "aws_sfn_state_machine" "orquestador_riesgos" {
  name     = "sfn-riesgos-informe-${var.ambiente}"
  role_arn = aws_iam_role.sfn_role.arn

  definition = templatefile("${path.module}/../stepfunctions/workflow.asl.json", {
    LambdaConsultasArn    = aws_lambda_function.consultas_datos.arn
    LambdaAgenteArn       = aws_lambda_function.agente_bedrock.arn
    LambdaValidadorArn    = aws_lambda_function.validador_determinista.arn
    LambdaRenderPdfArn    = aws_lambda_function.render_pdf.arn
    ColaRevisionHumanaUrl = aws_sqs_queue.revision_humana.id
  })
}

output "step_function_arn" {
  value = aws_sfn_state_machine.orquestador_riesgos.arn
}

output "bucket_informes_name" {
  value = aws_s3_bucket.informes_finales.id
}

output "cola_revision_url" {
  value = aws_sqs_queue.revision_humana.id
}