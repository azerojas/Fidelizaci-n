locals {
  apis = [
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudscheduler.googleapis.com",
    "compute.googleapis.com",
    "monitoring.googleapis.com",
    "pubsub.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
    "sqladmin.googleapis.com",
  ]

  issuer = { ACCESS_TOKEN_ISSUER = "identity", ACCESS_TOKEN_PUBLIC_KEY = var.access_token_public_key }

  backends = {
    identity = {
      env = {
        MESSAGING_PROVIDER     = var.messaging_provider
        OTP_DAILY_CAP          = tostring(var.otp_daily_cap)
        TRUST_CLIENT_IP_HEADER = "true"
      }
      secrets = [
        "DATABASE_URL", "AUTH_DATABASE_URL", "CUSTOMER_DATABASE_URL",
        "ACCESS_TOKEN_PRIVATE_KEY", "FIELD_KEYS", "INDEX_KEY", "TURNSTILE_SECRET",
      ]
      consumes = []
    }
    loyalty = {
      env      = merge(local.issuer, { NETWORK_ENABLED = tostring(var.network_enabled) })
      secrets  = ["DATABASE_URL", "CUSTOMER_DATABASE_URL", "NETWORK_DATABASE_URL", "QR_PRIVATE_KEY"]
      consumes = ["payments"]
    }
    payments = {
      env      = merge(local.issuer, { GOOGLE_PROJECT = var.project_id, TRUST_CLIENT_IP_HEADER = "true" })
      secrets  = ["DATABASE_URL", "CUSTOMER_DATABASE_URL", "FIELD_KEYS", "INDEX_KEY"]
      consumes = ["booking"]
    }
    booking = {
      env      = local.issuer
      secrets  = ["DATABASE_URL", "CUSTOMER_DATABASE_URL"]
      consumes = ["payments"]
    }
    engagement = {
      env      = local.issuer
      secrets  = ["DATABASE_URL", "CUSTOMER_DATABASE_URL"]
      consumes = ["identity", "loyalty", "payments", "booking"]
    }
  }

  jobs = {
    loyalty-reconcile   = { service = "loyalty", module = "loyalty.reconcile", schedule = "0 * * * *", secrets = ["AUDITOR_DATABASE_URL"] }
    loyalty-maintenance = { service = "loyalty", module = "loyalty.maintenance", schedule = "20 3 * * *", secrets = ["DATABASE_URL", "WORKER_DATABASE_URL"] }
    booking-expire      = { service = "booking", module = "booking.expire", schedule = "* * * * *", secrets = ["DATABASE_URL", "WORKER_DATABASE_URL"] }
    engagement-send     = { service = "engagement", module = "engagement.send", schedule = "*/5 9-19 * * *", secrets = ["DATABASE_URL", "WORKER_DATABASE_URL", "VAPID_PRIVATE_KEY", "VAPID_CONTACT"] }
    payments-cleanup    = { service = "payments", module = "payments.cleanup", schedule = "10 * * * *", secrets = ["WORKER_DATABASE_URL"] }
    booking-cleanup     = { service = "booking", module = "booking.cleanup", schedule = "50 3 * * *", secrets = ["WORKER_DATABASE_URL"] }
    engagement-cleanup  = { service = "engagement", module = "engagement.cleanup", schedule = "0 4 * * *", secrets = ["WORKER_DATABASE_URL"] }
    identity-cleanup    = { service = "identity", module = "identity.cleanup", schedule = "40 3 * * *", secrets = ["AUTH_DATABASE_URL"] }
  }

  secrets = toset(flatten([
    for name, service in local.backends : [
      for secret in distinct(concat(
        service.secrets,
        ["MIGRATION_DATABASE_URL", "PUBLISHER_DATABASE_URL"],
        flatten([for job in local.jobs : job.secrets if job.service == name]),
      )) : "${name}/${secret}"
    ]
  ]))

  secret_ids      = { for item in local.secrets : item => lower(replace(replace(item, "/", "-"), "_", "-")) }
  invoker_account = google_service_account.pubsub.email
}

resource "google_project_service" "api" {
  for_each           = toset(local.apis)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "images" {
  project       = var.project_id
  location      = var.region
  repository_id = "fidelizacion"
  format        = "DOCKER"
  docker_config {
    immutable_tags = true
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret" "secret" {
  for_each  = local.secret_ids
  project   = var.project_id
  secret_id = each.value
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}
