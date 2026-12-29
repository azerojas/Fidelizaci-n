output "address" {
  value = google_compute_global_address.edge.address
}

output "secrets_to_fill" {
  value = sort(values(local.secret_ids))
}

output "database_private_ip" {
  value = google_sql_database_instance.main.private_ip_address
}
