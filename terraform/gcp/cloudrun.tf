resource "google_cloud_run_v2_service" "api" {
  count    = var.api_image != "" ? 1 : 0
  name     = "polymarket-api"
  location = var.region

  template {
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image = var.api_image

      ports {
        container_port = 8000
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service_iam_member" "api_public" {
  count    = var.api_image != "" ? 1 : 0
  name     = google_cloud_run_v2_service.api[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service" "frontend" {
  count    = var.frontend_image != "" ? 1 : 0
  name     = "polymarket-frontend"
  location = var.region

  template {
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image = var.frontend_image

      ports {
        container_port = 3000
      }

      env {
        name  = "API_URL"
        value = var.api_image != "" ? google_cloud_run_v2_service.api[0].uri : ""
      }

      env {
        name  = "NEXT_PUBLIC_API_URL"
        value = var.api_image != "" ? google_cloud_run_v2_service.api[0].uri : ""
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "256Mi"
        }
      }
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service_iam_member" "frontend_public" {
  count    = var.frontend_image != "" ? 1 : 0
  name     = google_cloud_run_v2_service.frontend[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}
