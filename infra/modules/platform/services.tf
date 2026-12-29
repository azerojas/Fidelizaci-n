resource "google_service_account" "backend" {
  for_each   = local.backends
  project    = var.project_id
  account_id = "svc-${each.key}"
}

resource "google_service_account" "edge" {
  for_each   = toset(["gateway", "customer-pwa", "business-panel"])
  project    = var.project_id
  account_id = "svc-${each.value}"
}

resource "google_secret_manager_secret_iam_member" "backend" {
  for_each  = local.secrets
  project   = var.project_id
  secret_id = google_secret_manager_secret.secret[each.value].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.backend[split("/", each.value)[0]].email}"
}

resource "google_project_iam_custom_role" "source_secrets" {
  project     = var.project_id
  role_id     = "paymentSourceSecrets"
  title       = "Claves de fuentes de pago"
  permissions = ["secretmanager.secrets.create", "secretmanager.versions.add", "secretmanager.versions.access"]
}

data "google_project" "current" {
  project_id = var.project_id
}

resource "google_project_iam_member" "source_secrets" {
  project = var.project_id
  role    = google_project_iam_custom_role.source_secrets.id
  member  = "serviceAccount:${google_service_account.backend["payments"].email}"
  condition {
    title      = "solo-fuentes-de-pago"
    expression = "resource.type == 'cloudresourcemanager.googleapis.com/Project' || resource.name.startsWith('projects/${data.google_project.current.number}/secrets/payment-source-')"
  }
}

resource "google_cloud_run_v2_service" "backend" {
  for_each         = local.backends
  project          = var.project_id
  name             = each.key
  location         = var.region
  ingress          = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  custom_audiences = ["${each.key}-internal"]

  template {
    service_account                  = google_service_account.backend[each.key].email
    max_instance_request_concurrency = 40
    timeout                          = "30s"
    scaling {
      min_instance_count = var.environment == "production" ? 1 : 0
      max_instance_count = lookup(var.max_instances, each.key, 3)
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        subnetwork = google_compute_subnetwork.run.id
      }
    }
    containers {
      image = var.images[each.key]
      resources {
        limits            = { cpu = "1", memory = "512Mi" }
        startup_cpu_boost = true
      }
      startup_probe {
        http_get {
          path = "/health/live"
        }
      }
      dynamic "env" {
        for_each = merge(each.value.env, { ENVIRONMENT = var.environment, POOL_SIZE = "2" }, each.key == "identity" ? {} : {
          INTERNAL_AUDIENCE        = "${each.key}-internal"
          INTERNAL_SERVICE_ACCOUNT = local.invoker_account
        })
        content {
          name  = "${upper(each.key)}_${env.key}"
          value = env.value
        }
      }
      dynamic "env" {
        for_each = toset(each.value.secrets)
        content {
          name = "${upper(each.key)}_${env.value}"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.secret["${each.key}/${env.value}"].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.backend]
}

resource "google_cloud_run_v2_service_iam_member" "gateway" {
  for_each = local.backends
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.backend[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.edge["gateway"].email}"
}

resource "google_cloud_run_v2_worker_pool" "publisher" {
  for_each = local.backends
  project  = var.project_id
  name     = "${each.key}-publisher"
  location = var.region

  scaling {
    manual_instance_count = 1
  }
  template {
    service_account = google_service_account.backend[each.key].email
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        subnetwork = google_compute_subnetwork.run.id
      }
    }
    containers {
      image   = var.images[each.key]
      command = ["python"]
      args    = ["-m", "${each.key}.publisher"]
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
      env {
        name  = "${upper(each.key)}_PUBSUB_PROJECT"
        value = var.project_id
      }
      env {
        name = "${upper(each.key)}_PUBLISHER_DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.secret["${each.key}/PUBLISHER_DATABASE_URL"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.backend]
}

resource "google_cloud_run_v2_service" "gateway" {
  project              = var.project_id
  name                 = "gateway"
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"
  invoker_iam_disabled = true

  template {
    service_account                  = google_service_account.edge["gateway"].email
    max_instance_request_concurrency = 80
    timeout                          = "30s"
    scaling {
      min_instance_count = var.environment == "production" ? 1 : 0
      max_instance_count = lookup(var.max_instances, "gateway", 5)
    }
    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        subnetwork = google_compute_subnetwork.run.id
      }
    }
    containers {
      image = var.images["gateway"]
      resources {
        limits = { cpu = "1", memory = "512Mi" }
      }
      startup_probe {
        http_get {
          path = "/health/live"
        }
      }
      dynamic "env" {
        for_each = merge(
          { for name, service in google_cloud_run_v2_service.backend : "${upper(name)}_URL" => service.uri },
          {
            ENVIRONMENT             = var.environment
            ALLOWED_ORIGINS         = jsonencode(["https://${var.customer_domain}", "https://${var.business_domain}"])
            ACCESS_TOKEN_PUBLIC_KEY = var.access_token_public_key
            CLIENT_IP_HEADER        = "x-lb-client-ip"
          },
        )
        content {
          name  = "GATEWAY_${env.key}"
          value = env.value
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service" "web" {
  for_each             = toset(["customer-pwa", "business-panel"])
  project              = var.project_id
  name                 = each.value
  location             = var.region
  ingress              = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"
  invoker_iam_disabled = true

  template {
    service_account = google_service_account.edge[each.value].email
    scaling {
      min_instance_count = 0
      max_instance_count = lookup(var.max_instances, each.value, 5)
    }
    containers {
      image = var.images[each.value]
      resources {
        limits            = { cpu = "1", memory = "512Mi" }
        startup_cpu_boost = true
      }
      dynamic "env" {
        for_each = {
          CUSTOMER_URL       = "https://${var.customer_domain}"
          NETWORK_ENABLED    = tostring(var.network_enabled)
          TURNSTILE_SITE_KEY = var.turnstile_site_key
          VAPID_PUBLIC_KEY   = var.vapid_public_key
        }
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
}
