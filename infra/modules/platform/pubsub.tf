locals {
  pubsub_agent = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
  subscriptions = merge([
    for consumer, service in local.backends : {
      for producer in service.consumes : "${consumer}-${producer}" => { consumer = consumer, producer = producer }
    }
  ]...)
}

resource "google_service_account" "pubsub" {
  project    = var.project_id
  account_id = "pubsub-push"
}

resource "google_service_account_iam_member" "pubsub_token" {
  service_account_id = google_service_account.pubsub.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = local.pubsub_agent
  depends_on         = [google_project_service.api]
}

resource "google_pubsub_topic" "events" {
  for_each                   = local.backends
  project                    = var.project_id
  name                       = "${each.key}-events"
  message_retention_duration = "604800s"
}

resource "google_pubsub_topic_iam_member" "publisher" {
  for_each = local.backends
  project  = var.project_id
  topic    = google_pubsub_topic.events[each.key].name
  role     = "roles/pubsub.publisher"
  member   = "serviceAccount:${google_service_account.backend[each.key].email}"
}

resource "google_pubsub_topic" "dead" {
  for_each = local.subscriptions
  project  = var.project_id
  name     = "${each.key}-fallidos"
}

resource "google_pubsub_subscription" "dead" {
  for_each                   = local.subscriptions
  project                    = var.project_id
  name                       = "${each.key}-fallidos"
  topic                      = google_pubsub_topic.dead[each.key].id
  message_retention_duration = "1209600s"
  expiration_policy {
    ttl = ""
  }
}

resource "google_pubsub_topic_iam_member" "dead" {
  for_each = local.subscriptions
  project  = var.project_id
  topic    = google_pubsub_topic.dead[each.key].name
  role     = "roles/pubsub.publisher"
  member   = local.pubsub_agent
}

resource "google_pubsub_subscription" "events" {
  for_each             = local.subscriptions
  project              = var.project_id
  name                 = each.key
  topic                = google_pubsub_topic.events[each.value.producer].id
  ack_deadline_seconds = 30

  push_config {
    push_endpoint = "${google_cloud_run_v2_service.backend[each.value.consumer].uri}/internal/events"
    oidc_token {
      service_account_email = google_service_account.pubsub.email
      audience              = "${each.value.consumer}-internal"
    }
  }
  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dead[each.key].id
    max_delivery_attempts = 10
  }
  retry_policy {
    minimum_backoff = "5s"
    maximum_backoff = "600s"
  }
  expiration_policy {
    ttl = ""
  }
  depends_on = [google_service_account_iam_member.pubsub_token]
}

resource "google_pubsub_subscription_iam_member" "events" {
  for_each     = local.subscriptions
  project      = var.project_id
  subscription = google_pubsub_subscription.events[each.key].name
  role         = "roles/pubsub.subscriber"
  member       = local.pubsub_agent
}

resource "google_cloud_run_v2_service_iam_member" "pubsub" {
  for_each = { for name, service in local.backends : name => service if length(service.consumes) > 0 }
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.backend[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.pubsub.email}"
}
