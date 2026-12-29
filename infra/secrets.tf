resource "tls_private_key" "jwt" {
  algorithm = "RSA"
  rsa_bits  = 2048
}

resource "random_password" "agent" {
  length  = 48
  special = false
}

locals {
  db_url = { for role, p in random_password.db : role =>
    "postgresql+psycopg://${role == "owner" ? "sanad_owner" : "${role}_app"}:${p.result}@${aws_db_instance.main.endpoint}/sanad?sslmode=require"
  }
  secrets = {
    admin = { ADMIN_DATABASE_URL = local.db_url.owner }
    identity = {
      DATABASE_URL    = local.db_url.identity
      JWT_PUBLIC_KEY  = tls_private_key.jwt.public_key_pem
      JWT_PRIVATE_KEY = tls_private_key.jwt.private_key_pem
    }
    gateway = {
      DATABASE_URL   = local.db_url.gateway
      JWT_PUBLIC_KEY = tls_private_key.jwt.public_key_pem
      AGENT_KEYS     = jsonencode({ invoice-reviewer = sha256(random_password.agent.result) })
    }
    review = {
      DATABASE_URL   = local.db_url.review
      JWT_PUBLIC_KEY = tls_private_key.jwt.public_key_pem
      AGENT_KEY      = random_password.agent.result
    }
  }
}

resource "aws_secretsmanager_secret" "service" {
  for_each                = toset(["admin", "identity", "gateway", "review", "anthropic"])
  name                    = "sanad/${each.key}"
  recovery_window_in_days = var.protect_data ? 30 : 0
}

# sanad/anthropic is left empty on purpose. Its value is set by hand (docs/deploy.md).
resource "aws_secretsmanager_secret_version" "service" {
  for_each      = toset(["admin", "identity", "gateway", "review"])
  secret_id     = aws_secretsmanager_secret.service[each.key].id
  secret_string = jsonencode(local.secrets[each.key])
}
