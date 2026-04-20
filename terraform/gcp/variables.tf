variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for all resources"
  type        = string
  default     = "us-central1"
}

variable "bq_dataset_id" {
  description = "BigQuery dataset ID"
  type        = string
  default     = "polymarket"
}

variable "gcs_location" {
  description = "GCS bucket location"
  type        = string
  default     = "US"
}

variable "api_image" {
  description = "Container image URL for the API service"
  type        = string
  default     = ""
}

variable "frontend_image" {
  description = "Container image URL for the frontend service"
  type        = string
  default     = ""
}

variable "create_vm" {
  description = "Whether to create a GCE VM for docker-compose deployment"
  type        = bool
  default     = false
}

variable "vm_zone" {
  description = "GCE zone for the pipeline VM"
  type        = string
  default     = "us-central1-a"
}

variable "vm_machine_type" {
  description = "Machine type for the pipeline VM"
  type        = string
  default     = "e2-standard-2"
}
