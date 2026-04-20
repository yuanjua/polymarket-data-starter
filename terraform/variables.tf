variable "minio_endpoint" {
  description = "MinIO server endpoint"
  type        = string
  default     = "localhost:9000"
}

variable "minio_access_key" {
  description = "MinIO access key"
  type        = string
  default     = "minioadmin"
}

variable "minio_secret_key" {
  description = "MinIO secret key"
  type        = string
  default     = "minioadmin"
  sensitive   = true
}
