resource "google_sql_database_instance" "main" {
  project             = var.project_id
  name                = "fidelizacion-${var.environment}"
  region              = var.region
  database_version    = "POSTGRES_18"
  deletion_protection = true
  depends_on          = [google_service_networking_connection.services]

  settings {
    tier                        = var.database_tier
    edition                     = "ENTERPRISE"
    availability_type           = var.database_available ? "REGIONAL" : "ZONAL"
    disk_autoresize             = true
    disk_autoresize_limit       = 100
    deletion_protection_enabled = true

    ip_configuration {
      ipv4_enabled    = false
      private_network = google_compute_network.main.id
      ssl_mode        = "ENCRYPTED_ONLY"
    }
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = 30
      }
    }
    database_flags {
      name  = "max_connections"
      value = "150"
    }
    maintenance_window {
      day          = 7
      hour         = 8
      update_track = "stable"
    }
    insights_config {
      query_insights_enabled  = true
      record_client_address   = false
      record_application_tags = false
    }
  }
}
