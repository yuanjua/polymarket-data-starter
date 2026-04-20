resource "google_compute_firewall" "pipeline_vm" {
  count   = var.create_vm ? 1 : 0
  name    = "polymarket-pipeline-allow"
  network = "default"

  allow {
    protocol = "tcp"
    ports    = ["22", "3000", "8000", "8080", "8123", "9001"]
  }

  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["polymarket-pipeline"]

  depends_on = [google_project_service.apis]
}

resource "google_compute_instance" "pipeline" {
  count        = var.create_vm ? 1 : 0
  name         = "polymarket-pipeline"
  machine_type = var.vm_machine_type
  zone         = var.vm_zone

  tags = ["polymarket-pipeline"]

  boot_disk {
    initialize_params {
      image = "projects/cos-cloud/global/images/family/cos-stable"
      size  = 30
      type  = "pd-balanced"
    }
  }

  network_interface {
    network = "default"
    access_config {}
  }

  metadata = {
    "gce-container-declaration" = yamlencode({
      spec = {
        containers = [{
          image = "docker/compose:latest"
        }]
      }
    })
  }

  metadata_startup_script = <<-SCRIPT
    #!/bin/bash
    set -e

    if ! command -v docker &>/dev/null; then
      echo "Installing Docker..."
      curl -fsSL https://get.docker.com | sh
      systemctl enable docker && systemctl start docker
      usermod -aG docker $${USER}
    fi

    if ! docker compose version &>/dev/null; then
      echo "Installing Docker Compose plugin..."
      mkdir -p /usr/local/lib/docker/cli-plugins
      curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$(uname -m)" \
        -o /usr/local/lib/docker/cli-plugins/docker-compose
      chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
    fi

    cd /opt
    if [ ! -d "poly-data-engineering" ]; then
      git clone --depth 1 https://github.com/YOUR_USERNAME/poly-data-engineering.git
    fi
    cd poly-data-engineering

    docker compose up -d --build

    echo "Pipeline stack started on $(hostname -I)"
  SCRIPT

  service_account {
    scopes = ["cloud-platform"]
  }

  depends_on = [google_project_service.apis]
}
