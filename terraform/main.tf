terraform {
  required_version = ">= 1.5"
  required_providers {
    minio = {
      source  = "aminueza/minio"
      version = "~> 2.0"
    }
  }
}

provider "minio" {
  minio_server   = var.minio_endpoint
  minio_user     = var.minio_access_key
  minio_password = var.minio_secret_key
  minio_ssl      = false
}

# Data-lake bucket for hourly Parquet archives
resource "minio_s3_bucket" "archive" {
  bucket = "polymarket-archive"
  acl    = "private"
}

# Separate bucket for raw data-lake dumps
resource "minio_s3_bucket" "datalake" {
  bucket = "polymarket-datalake"
  acl    = "private"
}
