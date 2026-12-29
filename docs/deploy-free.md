# Running Sanad on the AWS Free plan

For a demo that cannot cost money. AWS's **Free plan** runs on sign-up credits: when they run out, or after six months, AWS closes the account instead of charging it. The script checks the plan first and stops on any other kind of account.

This version keeps the parts that are cheap to run for real: S3, Lambda, SQS, IAM roles and CloudFront. One small server replaces the cluster and the managed database. The [full design](deploy.md) with EKS and RDS is tested in CI instead, on a throwaway Kubernetes cluster.

| | Free plan | Full design |
|---|---|---|
| Services | Docker Compose on one `t3.small` | EKS, scaling with the queue |
| Database | Postgres container | RDS |
| Uploads | S3 → Lambda → SQS | The same |
| HTTPS | CloudFront | Load balancer and your own domain |
| Uses about | $20 of credits a month | $150 to $200 a month |

## Start it

1. [Create an AWS account](https://aws.amazon.com/free/) and choose the **Free plan**, not the Paid plan.
2. Sign in to the console and choose the **N. Virginia (us-east-1)** region.
3. Open **CloudShell**, the terminal icon in the top bar. It is already signed in, so you never need to create or copy AWS keys.
4. Run:

```bash
git clone https://github.com/sakshikalra24/sanad && cd sanad
```

```bash
deploy/free/sanad.sh up
```

It prints the address when the app is ready. Anyone with the address can create a workspace, so upload only made-up documents.

## Stop it

Do this after recording a demo, so the credits last:

```bash
deploy/free/sanad.sh down
```

This deletes the server, the database and every upload.

## Stay free

- Do not choose **Upgrade plan**, and do not join an AWS Organization, which upgrades the account by itself.
- Check what is left with `deploy/free/sanad.sh check`.

## Limits

- One server means no failover, and its database is not backed up.
- CloudFront reaches the server over plain HTTP. Only CloudFront is allowed to connect, but use the full design for anything real.
- Restarting the server from the console changes its address and breaks the site. Run `down` and `up` instead.
