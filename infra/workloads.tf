# Each workload gets its own role, limited to what it uses, through EKS Pod Identity.
locals {
  workloads = {
    gateway          = { namespace = "sanad", policy = data.aws_iam_policy_document.gateway.json }
    review           = { namespace = "sanad", policy = data.aws_iam_policy_document.review.json }
    external-secrets = { namespace = "external-secrets", policy = data.aws_iam_policy_document.external_secrets.json }
    keda-operator    = { namespace = "keda", policy = data.aws_iam_policy_document.keda.json }
    # Published by the controller's project; see policies/README.md.
    aws-load-balancer-controller = { namespace = "kube-system", policy = file("${path.module}/policies/aws-load-balancer-controller.json") }
  }
}

data "aws_iam_policy_document" "gateway" {
  statement {
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:${data.aws_partition.here.partition}:bedrock:${var.region}::foundation-model/amazon.titan-embed-text-v2:0"]
  }
}

data "aws_iam_policy_document" "review" {
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.uploads.arn}/*"]
  }
  statement {
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage"]
    resources = [aws_sqs_queue.jobs.arn]
  }
}

data "aws_iam_policy_document" "external_secrets" {
  statement {
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = ["arn:${data.aws_partition.here.partition}:secretsmanager:${var.region}:${local.account}:secret:sanad/*"]
  }
}

data "aws_iam_policy_document" "keda" {
  statement {
    actions   = ["sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.jobs.arn]
  }
}

data "aws_iam_policy_document" "pod_identity" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account]
    }
  }
}

resource "aws_iam_role" "workload" {
  for_each           = local.workloads
  name               = "${local.name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.pod_identity.json
}

# A managed policy, because the load balancer controller's is too long to be inline.
resource "aws_iam_policy" "workload" {
  for_each = local.workloads
  name     = "${local.name}-${each.key}"
  policy   = each.value.policy
}

resource "aws_iam_role_policy_attachment" "workload" {
  for_each   = local.workloads
  role       = aws_iam_role.workload[each.key].name
  policy_arn = aws_iam_policy.workload[each.key].arn
}

resource "aws_eks_pod_identity_association" "workload" {
  for_each        = local.workloads
  cluster_name    = aws_eks_cluster.main.name
  namespace       = each.value.namespace
  service_account = each.key
  role_arn        = aws_iam_role.workload[each.key].arn
}

resource "helm_release" "load_balancer_controller" {
  name       = "aws-load-balancer-controller"
  namespace  = "kube-system"
  repository = "https://aws.github.io/eks-charts"
  chart      = "aws-load-balancer-controller"
  version    = "~> 3.0"
  values = [yamlencode({
    clusterName    = aws_eks_cluster.main.name
    region         = var.region
    vpcId          = aws_vpc.main.id
    serviceAccount = { name = "aws-load-balancer-controller" }
  })]
  depends_on = [aws_eks_node_group.main, aws_eks_pod_identity_association.workload, aws_iam_role_policy_attachment.workload]
}

resource "helm_release" "keda" {
  name             = "keda"
  namespace        = "keda"
  create_namespace = true
  repository       = "https://kedacore.github.io/charts"
  chart            = "keda"
  version          = "~> 2.20"
  depends_on       = [helm_release.load_balancer_controller]
}

resource "helm_release" "external_secrets" {
  name             = "external-secrets"
  namespace        = "external-secrets"
  create_namespace = true
  repository       = "https://charts.external-secrets.io"
  chart            = "external-secrets"
  version          = "~> 3.0"
  depends_on       = [helm_release.load_balancer_controller]
}
