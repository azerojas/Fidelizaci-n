variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "customer_domain" {
  type = string
}

variable "business_domain" {
  type = string
}

variable "database_tier" {
  type = string
}

variable "access_token_public_key" {
  type = string
}

variable "vapid_public_key" {
  type = string
}

variable "turnstile_site_key" {
  type = string
}

variable "messaging_provider" {
  type = string
}

variable "otp_daily_cap" {
  type = number
}

variable "billing_account" {
  type = string
}

variable "alert_email" {
  type = string
}

variable "images" {
  type = map(string)
}

variable "monthly_budget_usd" {
  type = number
}
