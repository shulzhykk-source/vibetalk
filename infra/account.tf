# Read-only: asks DigitalOcean about our account. Creates nothing.
data "digitalocean_account" "me" {}

output "account_status" {
  value = data.digitalocean_account.me.status
}

output "droplet_limit" {
  value = data.digitalocean_account.me.droplet_limit
}