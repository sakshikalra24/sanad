# Deploying to AWS

> This creates resources that cost money while they exist: roughly **$150 to $200 a month** if left running, mostly the EKS cluster, its two nodes, the NAT gateway, the load balancer and the database. Check the [AWS calculator](https://calculator.aws) for your region, and [tear it down](#tear-it-down) after a demo.

You need an AWS account, the AWS CLI signed in as an administrator, Terraform 1.11+, `kubectl`, and an Anthropic API key.

## 1. Create the infrastructure

Create a private, versioned S3 bucket for Terraform's state. Then, in `infra/`:

```bash
cp example.tfvars terraform.tfvars   # edit it
terraform init -backend-config="bucket=YOUR_STATE_BUCKET" -backend-config="region=us-east-1"
terraform apply
```

If your account already has a GitHub OIDC provider, import it first, because AWS allows only one.

Confirm the alert email that AWS sends you.

## 2. Two manual steps

Store the Anthropic key. Put `{"ANTHROPIC_API_KEY": "..."}` in a file, so the key stays out of your shell history, and delete the file afterwards:

```bash
aws secretsmanager put-secret-value --secret-id sanad/anthropic --secret-string file://key.json
```

Give the deploy role access to its namespace:

```bash
aws eks update-kubeconfig --name sanad
kubectl apply -f cluster-access.yaml
```

## 3. Turn on deployment

1. In GitHub, create an environment named `production`. Limit it to the `main` branch, and add yourself as a reviewer if you want to approve each release.
2. Add the values from `terraform output github_variables` as variables of that environment.
3. Optional: add `CERTIFICATE_ARN`, a certificate from AWS Certificate Manager for a domain you own. **Without it the site uses plain HTTP, so use only made-up data and passwords.**
4. Set the *repository* variable `DEPLOY_ENABLED` to `true` and push to `main`.

The workflow summary shows the address. With a domain, point its DNS record there.

## Tear it down

Delete the load balancer first. Kubernetes created it, so Terraform does not know about it and would get stuck:

```bash
kubectl -n sanad delete ingress sanad
terraform destroy
```

Set `DEPLOY_ENABLED` back to `false`. With the default `protect_data = false`, this deletes the database and every uploaded file.
