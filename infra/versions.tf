terraform {
  required_version = ">= 1.11"
  required_providers {
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    helm    = { source = "hashicorp/helm", version = "~> 3.0" }
    random  = { source = "hashicorp/random", version = "~> 3.7" }
    tls     = { source = "hashicorp/tls", version = "~> 4.0" }
  }
  # State holds generated passwords, so it lives in a private, encrypted, versioned bucket.
  # terraform init -backend-config="bucket=<your-state-bucket>" -backend-config="region=<region>"
  backend "s3" {
    key          = "sanad/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = { Project = "sanad", ManagedBy = "terraform" } }
}

provider "helm" {
  kubernetes = {
    host                   = aws_eks_cluster.main.endpoint
    cluster_ca_certificate = base64decode(aws_eks_cluster.main.certificate_authority[0].data)
    exec = {
      api_version = "client.authentication.k8s.io/v1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", aws_eks_cluster.main.name, "--region", var.region]
    }
  }
}

data "aws_caller_identity" "me" {}
data "aws_partition" "here" {}
data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

locals {
  name    = "sanad"
  account = data.aws_caller_identity.me.account_id
  zones   = slice(data.aws_availability_zones.available.names, 0, 2)
}
