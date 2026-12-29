resource "google_monitoring_notification_channel" "email" {
  project      = var.project_id
  display_name = "Correo de guardia"
  type         = "email"
  labels       = { email_address = var.alert_email }
  depends_on   = [google_project_service.api]
}

locals {
  thresholds = {
    fallidos = {
      title   = "Eventos fallidos sin procesar"
      filter  = "resource.type = \"pubsub_subscription\" AND resource.labels.subscription_id = monitoring.regex.full_match(\".*-fallidos\") AND metric.type = \"pubsub.googleapis.com/subscription/num_undelivered_messages\""
      aligner = "ALIGN_MAX"
      limit   = 0
      wait    = "0s"
    }
    retraso = {
      title   = "Eventos sin entregar por más de 5 minutos"
      filter  = "resource.type = \"pubsub_subscription\" AND resource.labels.subscription_id != monitoring.regex.full_match(\".*-fallidos\") AND metric.type = \"pubsub.googleapis.com/subscription/oldest_unacked_message_age\""
      aligner = "ALIGN_MAX"
      limit   = 300
      wait    = "0s"
    }
    errores = {
      title   = "Errores 5xx sostenidos"
      filter  = "resource.type = \"cloud_run_revision\" AND metric.type = \"run.googleapis.com/request_count\" AND metric.labels.response_code_class = \"5xx\""
      aligner = "ALIGN_RATE"
      limit   = 0.1
      wait    = "300s"
    }
    base = {
      title   = "Conexiones altas en la base"
      filter  = "resource.type = \"cloudsql_database\" AND metric.type = \"cloudsql.googleapis.com/database/postgresql/num_backends\""
      aligner = "ALIGN_MAX"
      limit   = 120
      wait    = "300s"
    }
    trabajos = {
      title   = "Trabajo programado con error"
      filter  = "resource.type = \"cloud_run_job\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\""
      aligner = "ALIGN_DELTA"
      limit   = 0
      wait    = "0s"
    }
  }
  logs = {
    saldos       = { title = "Diferencia entre saldo e historial", filter = "jsonPayload.message = \"balance_mismatch\"" }
    dispositivos = { title = "Celulares de cobro sin señal", filter = "jsonPayload.message = \"devices_checked\" AND jsonPayload.count > 0" }
  }
}

resource "google_monitoring_alert_policy" "threshold" {
  for_each              = local.thresholds
  project               = var.project_id
  display_name          = each.value.title
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.email.id]
  conditions {
    display_name = each.value.title
    condition_threshold {
      filter          = each.value.filter
      comparison      = "COMPARISON_GT"
      threshold_value = each.value.limit
      duration        = each.value.wait
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = each.value.aligner
      }
    }
  }
}

resource "google_monitoring_alert_policy" "log" {
  for_each              = local.logs
  project               = var.project_id
  display_name          = each.value.title
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.email.id]
  conditions {
    display_name = each.value.title
    condition_matched_log {
      filter = each.value.filter
    }
  }
  alert_strategy {
    notification_rate_limit {
      period = "3600s"
    }
  }
}

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "Fidelización ${var.environment}"
  budget_filter {
    projects = ["projects/${data.google_project.current.number}"]
  }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.monthly_budget_usd)
    }
  }
  dynamic "threshold_rules" {
    for_each = [0.5, 0.8, 1]
    content {
      threshold_percent = threshold_rules.value
    }
  }
  all_updates_rule {
    monitoring_notification_channels = [google_monitoring_notification_channel.email.id]
  }
}
