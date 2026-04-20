output "bigquery_dataset" {
  value = google_bigquery_dataset.polymarket.dataset_id
}

output "gcs_raw_bucket" {
  value = google_storage_bucket.raw.name
}

output "gcs_archive_bucket" {
  value = google_storage_bucket.archive.name
}

output "api_url" {
  value = length(google_cloud_run_v2_service.api) > 0 ? google_cloud_run_v2_service.api[0].uri : ""
}

output "frontend_url" {
  value = length(google_cloud_run_v2_service.frontend) > 0 ? google_cloud_run_v2_service.frontend[0].uri : ""
}

output "vm_ip" {
  value       = var.create_vm ? google_compute_instance.pipeline[0].network_interface[0].access_config[0].nat_ip : ""
  description = "Public IP of the docker-compose pipeline VM"
}
