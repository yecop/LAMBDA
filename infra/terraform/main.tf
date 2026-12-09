terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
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

# 1. Llave KMS dedicada para cifrado de informes, colas y secretos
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

# 4. Rol IAM base para ejecución de Lambdas con Permission Boundary opcional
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