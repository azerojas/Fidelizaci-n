variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "Usa staging o production."
  }
}

variable "customer_domain" {
  type = string
}

variable "business_domain" {
  type = string
}

variable "images" {
  type        = map(string)
  description = "Imagen por digest de cada componente"
  validation {
    condition     = alltrue([for image in values(var.images) : can(regex("@sha256:[0-9a-f]{64}$", image))])
    error_message = "Cada imagen debe fijarse por digest."
  }
}

variable "database_tier" {
  type = string
}

variable "database_available" {
  type    = bool
  default = false
}

variable "max_instances" {
  type    = map(number)
  default = {}
}

variable "vapid_public_key" {
  type = string
}

variable "turnstile_site_key" {
  type = string
}

variable "access_token_public_key" {
  type = string
}

variable "messaging_provider" {
  type = string
}

variable "otp_daily_cap" {
  type        = number
  description = "Máximo de SMS con código por día; al llegar, nadie más puede entrar hasta el día siguiente"
}

variable "network_enabled" {
  type    = bool
  default = false
}

variable "billing_account" {
  type = string
}

variable "monthly_budget_usd" {
  type = number
}

variable "alert_email" {
  type = string
}
