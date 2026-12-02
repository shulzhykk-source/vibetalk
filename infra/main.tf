data "digitalocean_ssh_key" "admin" {
  name = "my-laptop"
}

resource "digitalocean_droplet" "test" {
  name     = "vibetalk-test"
  region   = "fra1"
  size     = "s-1vcpu-1gb"
  image    = "ubuntu-24-04-x64"
  ssh_keys = [data.digitalocean_ssh_key.admin.id]
  tags     = ["vibetalk", "test"]
}

resource "digitalocean_firewall" "test" {
  name        = "vibetalk-test"
  droplet_ids = [digitalocean_droplet.test.id]

  inbound_rule {
    protocol         = "tcp"
    port_range       = "22"
    source_addresses = ["0.0.0.0/0", "::/0"]
  }

  outbound_rule {
    protocol              = "tcp"
    port_range            = "1-65535"
    destination_addresses = ["0.0.0.0/0", "::/0"]
  }

  outbound_rule {
    protocol              = "udp"
    port_range            = "1-65535"
    destination_addresses = ["0.0.0.0/0", "::/0"]
  }

  outbound_rule {
    protocol              = "icmp"
    destination_addresses = ["0.0.0.0/0", "::/0"]
  }
}

output "test_server_ip" {
  value = digitalocean_droplet.test.ipv4_address
}