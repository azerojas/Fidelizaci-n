terraform {
  required_version = ">= 1.17"
  backend "gcs" {
    prefix = "production"
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
}

module "platform" {
  source                  = "../../modules/platform"
  environment             = "production"
  project_id              = var.project_id
  region                  = var.region
  customer_domain         = var.customer_domain
  business_domain         = var.business_domain
  images                  = var.images
  database_tier           = var.database_tier
  database_available      = true
  access_token_public_key = var.access_token_public_key
  vapid_public_key        = var.vapid_public_key
  turnstile_site_key      = var.turnstile_site_key
  messaging_provider      = var.messaging_provider
  otp_daily_cap           = var.otp_daily_cap
  network_enabled         = false
  billing_account         = var.billing_account
  monthly_budget_usd      = var.monthly_budget_usd
  alert_email             = var.alert_email
}

output "address" {
  value = module.platform.address
}

output "secrets_to_fill" {
  value = module.platform.secrets_to_fill
}
