# The home Mac (tunnel AriM4, made by hand like the Pi's): only its routes, DNS and Access apps live here.
# It is switched on and off on the Mac by starting and stopping cloudflared; this config stays.
locals {
  # key doubles as the Access app type: "ssh" and "vnc" are rendered in the browser
  mac_hosts = {
    ssh = { host = "shiba.${var.domain}", service = "ssh://localhost:22" }
    vnc = { host = "akita.${var.domain}", service = "tcp://localhost:5900" }
  }
}

resource "cloudflare_zero_trust_tunnel_cloudflared_config" "mac" {
  account_id = var.account_id
  tunnel_id  = var.mac_tunnel_id
  source     = "cloudflare"

  config = {
    ingress = concat(
      [for h in values(local.mac_hosts) : { hostname = h.host, service = h.service }],
      [{ service = "http_status:404" }],
    )
  }
}

resource "cloudflare_dns_record" "mac" {
  for_each = local.mac_hosts

  zone_id = var.zone_id
  name    = each.value.host
  type    = "CNAME"
  content = "${var.mac_tunnel_id}.cfargotunnel.com"
  proxied = true
  ttl     = 1
}

resource "cloudflare_zero_trust_access_application" "mac" {
  for_each = local.mac_hosts

  account_id           = var.account_id
  name                 = "mac ${each.key}"
  type                 = each.key
  domain               = each.value.host
  session_duration     = "24h" # a shell: shorter than the 168h elsewhere
  app_launcher_visible = false
  policies             = [{ id = cloudflare_zero_trust_access_policy.admins.id, precedence = 1 }]
}

# Access signs a short-lived SSH cert per browser session; sshd on the Mac trusts this CA.
resource "cloudflare_zero_trust_access_short_lived_certificate" "mac_ssh" {
  account_id = var.account_id
  app_id     = cloudflare_zero_trust_access_application.mac["ssh"].id
}
