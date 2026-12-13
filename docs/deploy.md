# AWS Deployment

The deployment has two separately managed parts:

1. The API/managed-database stack is created by
   `deploy/cloud-formation.yaml`. It includes the VPC, security groups,
   Application Load Balancer, Auto Scaling group, EC2 launch template,
   Secrets Manager secret, and RDS MySQL database.
2. The website bucket is created by `deploy/create_website.sh`. It is not
   included in the API stack and is deleted by `deploy/delete_website.sh`.

## Architecture

```text
Browser -> S3 static website -> browser API calls -> ALB -> EC2 ASG -> RDS MySQL
                                      |
                                      +-> public port 80 load-balancer security group
                                           EC2 security group permits HTTP only from ALB
                                           RDS security group permits MySQL only from EC2
```

The browser downloads HTML, CSS, and JavaScript from S3. JavaScript calls the
load balancer, which distributes API traffic to healthy EC2 instances. All
instances use the same RDS database and the shared Secrets Manager credential,
so application state remains consistent.

## Prerequisites

- AWS CLI configured for the course account
- Permission to use CloudFormation, EC2, ELB, RDS, Secrets Manager, and S3
- A public CIDR for SSH, such as `203.0.113.10/32`
- The repository's `main` branch available at the configured GitHub URL

```bash
REGION="us-east-1"
STACK="sport-equipment-phase2"
SSH_CIDR="$(curl -fsS https://checkip.amazonaws.com)/32"
BUCKET="sport-equipment-phase2-$(whoami | tr '[:upper:]' '[:lower:]')"
aws configure set region "$REGION"
```

Choose a globally unique bucket name if `$(whoami)` is already used by an
existing bucket.

## 1. Create the API, database, load balancer, and scaling group

Run from the repository root:

```bash
aws cloudformation deploy \
  --stack-name "$STACK" \
  --template-file deploy/cloud-formation.yaml \
  --region "$REGION" \
  --parameter-overrides \
    GitHubUsername=cs390f26 \
    SSHCidr="$SSH_CIDR" \
  --capabilities CAPABILITY_IAM
```

This is also the command used to update the stack. CloudFormation creates or
updates RDS, Secrets Manager, the ALB, security groups, target group, launch
template, and Auto Scaling group. The launch template uses
`deploy/userdata.sh`; userdata clones the repository and records the database
host and secret ARN. The app reads the password from Secrets Manager with
boto3 when it starts, creates or verifies the schema, and starts Gunicorn on
port 80.

Pushing Python code to GitHub does not update existing EC2 instances. Userdata
runs only when EC2 instances are newly provisioned. In addition, rerunning
`aws cloudformation deploy` with an unchanged template does not automatically
replace existing instances.

Wait for completion:

```bash
aws cloudformation wait stack-create-complete \
  --stack-name "$STACK" \
  --region "$REGION"

aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --region "$REGION" \
  --query "Stacks[0].Outputs" \
  --output table
```

Read the `WebsiteURL` output to obtain the public load-balancer address. It
usually looks like `http://<name>.<region>.elb.amazonaws.com`. The health
endpoint is `http://<WebsiteURL>/health`.

To find the address in a shell:

```bash
API_URL=$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='WebsiteURL'].OutputValue" \
  --output text)
echo "$API_URL"
```

## 2. Deploy Updated Python Code

After pushing code or userdata changes to the `main` branch, replace the ASG
instances with a rolling instance refresh:

```bash
bash deploy/refresh_instances.sh "$STACK" "$REGION"
```

The script reads the ASG name from the CloudFormation output, starts the
refresh, keeps at least 100 percent of desired healthy capacity while instances
are replaced, and waits for a successful result. Each replacement runs
`deploy/userdata.sh` and clones the latest `main` branch.

You can also perform the refresh without the script:

```bash
ASG_NAME=$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='AutoScalingGroupName'].OutputValue" \
  --output text)

aws autoscaling start-instance-refresh \
  --region "$REGION" \
  --auto-scaling-group-name "$ASG_NAME" \
  --preferences '{"MinHealthyPercentage":100,"InstanceWarmup":300}'
```

## 3. Create and upload the website bucket

The static website is a separate deployment. Use a globally unique bucket
name, then run:

```bash
bash deploy/create_website.sh "$BUCKET" "$API_URL" "$REGION"
```

The script creates the bucket, permits public website reads, replaces
`src/ui/config.js`'s API placeholder in a temporary upload copy, and uploads
all HTML, CSS, and JavaScript. It does not modify the source file.

The resulting S3 website URL is printed by the script and normally has this
form:

```text
http://BUCKET-NAME.s3-website-REGION.amazonaws.com/equipment.html
```

## 4. Deployment debugging

EC2 startup output is written to `/var/log/cloud-init-output.log`.
Application logs are available from systemd:

```bash
sudo journalctl -u equipment.service
```

CloudWatch/EC2 Auto Scaling activity shows replacement and capacity changes.
The target group can also be inspected in the EC2 console by the
`TargetGroupARN` stack output.

## 5. Scaling

The Auto Scaling group is configured for `DesiredCapacity=1`, `MinSize=1`, and
`MaxSize=3`. CPU target tracking keeps average ASG CPU near 50 percent.
Instances run in two public subnets and register automatically with the ALB
target group. ELB health checks call `/health`; unhealthy instances are
replaced by the ASG.

```bash
aws autoscaling describe-auto-scaling-groups \
    --region "$REGION" \
    --query 'AutoScalingGroups[].{Min:MinSize,Max:MaxSize,Desired:DesiredCapacity,Current:length(Instances)}' \
    --output table
```

Generate website traffic with the following command to test auto scaling.

```bash
hey -z 5m -c 200 "$API_URL/equipment"
```

## 6. Delete the website bucket

Delete static content separately:

```bash
bash deploy/delete_website.sh "$BUCKET"
```

## 7. Delete the API deployment

Delete the CloudFormation stack only after the website bucket is removed:

```bash
aws cloudformation delete-stack \
  --stack-name "$STACK" \
  --region "$REGION"

aws cloudformation wait stack-delete-complete \
  --stack-name "$STACK" \
  --region "$REGION"
```

This deletes the ALB, ASG, launch template, EC2 capacity, RDS instance, secret,
security groups, subnets, and VPC created by the API stack.
