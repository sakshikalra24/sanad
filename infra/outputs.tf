output "github_variables" {
  description = "Set these as variables of the repository's \"production\" environment"
  value = {
    AWS_REGION      = var.region
    AWS_DEPLOY_ROLE = aws_iam_role.deploy.arn
    ECR_REGISTRY    = "${local.account}.dkr.ecr.${var.region}.amazonaws.com"
    UPLOADS_BUCKET  = aws_s3_bucket.uploads.bucket
    JOBS_QUEUE_URL  = aws_sqs_queue.jobs.url
  }
}
