terraform {
  required_version = ">= 1.6"

  required_providers {
    digitalocean = {
      source  = "digitalocean/digitalocean"
      version = "~> 2.0"
    }
  }
}

# The API token is read from the DIGITALOCEAN_TOKEN environment variable,
# so it is never written into any file.
provider "digitalocean" {}