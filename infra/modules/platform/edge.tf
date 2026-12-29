locals {
  edge = {
    gateway        = google_cloud_run_v2_service.gateway.name
    customer-pwa   = google_cloud_run_v2_service.web["customer-pwa"].name
    business-panel = google_cloud_run_v2_service.web["business-panel"].name
  }
  hosts = { customer-pwa = var.customer_domain, business-panel = var.business_domain }
}

resource "google_compute_global_address" "edge" {
  project    = var.project_id
  name       = "entrada"
  depends_on = [google_project_service.api]
}

resource "google_compute_region_network_endpoint_group" "edge" {
  for_each              = local.edge
  project               = var.project_id
  name                  = each.key
  region                = var.region
  network_endpoint_type = "SERVERLESS"
  cloud_run {
    service = each.value
  }
}

resource "google_compute_security_policy" "edge" {
  project = var.project_id
  name    = "entrada"

  rule {
    action   = "throttle"
    priority = 1000
    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
    rate_limit_options {
      conform_action = "allow"
      exceed_action  = "deny(429)"
      enforce_on_key = "IP"
      rate_limit_threshold {
        count        = 3000
        interval_sec = 60
      }
    }
  }
  rule {
    action   = "allow"
    priority = 2147483647
    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
  }
}

resource "google_compute_backend_service" "edge" {
  for_each               = local.edge
  project                = var.project_id
  name                   = each.key
  load_balancing_scheme  = "EXTERNAL_MANAGED"
  protocol               = "HTTPS"
  security_policy        = google_compute_security_policy.edge.id
  custom_request_headers = ["X-LB-Client-IP:{client_ip_address}"]
  enable_cdn             = each.key != "gateway"
  dynamic "cdn_policy" {
    for_each = each.key == "gateway" ? [] : [1]
    content {
      cache_mode = "USE_ORIGIN_HEADERS"
      cache_key_policy {
        include_host         = true
        include_protocol     = true
        include_query_string = true
      }
    }
  }
  backend {
    group = google_compute_region_network_endpoint_group.edge[each.key].id
  }
  log_config {
    enable = false
  }
}

resource "google_compute_url_map" "edge" {
  project         = var.project_id
  name            = "entrada"
  default_service = google_compute_backend_service.edge["customer-pwa"].id

  dynamic "host_rule" {
    for_each = local.hosts
    content {
      hosts        = [host_rule.value]
      path_matcher = host_rule.key
    }
  }
  dynamic "path_matcher" {
    for_each = local.hosts
    content {
      name            = path_matcher.key
      default_service = google_compute_backend_service.edge[path_matcher.key].id
      route_rules {
        priority = 1
        match_rules {
          prefix_match = "/api/"
        }
        route_action {
          url_rewrite {
            path_prefix_rewrite = "/"
          }
          weighted_backend_services {
            backend_service = google_compute_backend_service.edge["gateway"].id
            weight          = 100
          }
        }
      }
    }
  }
}

resource "google_compute_managed_ssl_certificate" "edge" {
  project = var.project_id
  name    = "entrada"
  managed {
    domains = [var.customer_domain, var.business_domain]
  }
}

resource "google_compute_ssl_policy" "edge" {
  project         = var.project_id
  name            = "moderno"
  profile         = "MODERN"
  min_tls_version = "TLS_1_2"
}

resource "google_compute_target_https_proxy" "edge" {
  project          = var.project_id
  name             = "entrada"
  url_map          = google_compute_url_map.edge.id
  ssl_certificates = [google_compute_managed_ssl_certificate.edge.id]
  ssl_policy       = google_compute_ssl_policy.edge.id
}

resource "google_compute_global_forwarding_rule" "https" {
  project               = var.project_id
  name                  = "https"
  target                = google_compute_target_https_proxy.edge.id
  ip_address            = google_compute_global_address.edge.id
  port_range            = "443"
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

resource "google_compute_url_map" "redirect" {
  project = var.project_id
  name    = "redirigir"
  default_url_redirect {
    https_redirect = true
    strip_query    = false
  }
}

resource "google_compute_target_http_proxy" "redirect" {
  project = var.project_id
  name    = "redirigir"
  url_map = google_compute_url_map.redirect.id
}

resource "google_compute_global_forwarding_rule" "http" {
  project               = var.project_id
  name                  = "http"
  target                = google_compute_target_http_proxy.redirect.id
  ip_address            = google_compute_global_address.edge.id
  port_range            = "80"
  load_balancing_scheme = "EXTERNAL_MANAGED"
}
