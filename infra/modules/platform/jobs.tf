locals {
  all_jobs = merge(
    { for name, job in local.jobs : name => merge(job, { command = ["python", "-m", job.module] }) },
    { for name, service in local.backends : "${name}-migrate" => {
      service  = name
      module   = ""
      schedule = null
      secrets  = ["MIGRATION_DATABASE_URL"]
      command  = ["alembic", "upgrade", "head"]
    } },
  )
}

resource "google_cloud_run_v2_job" "job" {
  for_each = local.all_jobs
  project  = var.project_id
  name     = each.key
  location = var.region

  template {
    template {
      service_account = google_service_account.backend[each.value.service].email
      max_retries     = 1
      timeout         = "900s"
      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"
        network_interfaces {
          subnetwork = google_compute_subnetwork.run.id
        }
      }
      containers {
        image   = var.images[each.value.service]
        command = [each.value.command[0]]
        args    = slice(each.value.command, 1, length(each.value.command))
        dynamic "env" {
          for_each = toset(each.value.secrets)
          content {
            name = "${upper(each.value.service)}_${env.value}"
            value_source {
              secret_key_ref {
                secret  = google_secret_manager_secret.secret["${each.value.service}/${env.value}"].secret_id
                version = "latest"
              }
            }
          }
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.backend]
}

resource "google_service_account" "scheduler" {
  project    = var.project_id
  account_id = "scheduler"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler" {
  for_each = local.jobs
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.job[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "job" {
  for_each  = local.jobs
  project   = var.project_id
  region    = var.region
  name      = each.key
  schedule  = each.value.schedule
  time_zone = "America/Lima"

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.job[each.key].name}:run"
    oauth_token {
      service_account_email = google_service_account.scheduler.email
    }
  }
}
