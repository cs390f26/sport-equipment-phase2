# AWS Deployment

The deployment has two separately managed parts:

1. The API/managed-database stack is created by
   `deploy/cloud-formation.yaml`. It includes the VPC, security groups,
   Application Load Balancer, Auto Scaling group, EC2 launch template,
   Secrets Manager secret, and RDS MySQL database.
2. The website bucket is created by `deploy/create_website.sh` and deleted by
   `deploy/delete_website.sh`. It is not included in the API stack.
   `deploy/deploy.sh` creates the stack and then the bucket.
   `deploy/teardown.sh` deletes the bucket and then the stack.

## Architecture

***Outside the VPC***                                             ***Inside the VPC***
```text
User's browser
    | pages
    v
S3 website bucket
    | API calls
    v
                                    Load balancer security group
                                    port 80 from the internet
                                        |
                                        v
                                    Application Load Balancer
                                        |
                                        v
                                    EC2 security group
                                    port 80 from the load balancer
                                    port 22 from your IP
                                        |
                                        v
Secrets Manager  <--- boto3 ------ Auto Scaling group
outside the VPC      at startup    1 to 3 EC2 instances
LabInstanceProfile                      |
no custom IAM role                      | SQL
                                        v
                                    Database security group
                                    port 3306 from the EC2 security group
                                        |
                                        v
                                    RDS MySQL
                                    private subnets
```

The browser downloads HTML, CSS, and JavaScript from S3. JavaScript calls the
load balancer, which distributes API traffic to healthy EC2 instances. When an
instance boots, it reads the database username and password from Secrets
Manager. That service is outside the VPC. The instance then connects to RDS
inside the VPC. All instances use the same database and the same secret, so
application state remains consistent.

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

## 1. Create the API stack and the website

Run from the repository root:

```bash
bash deploy/deploy.sh
```

This creates or updates the CloudFormation stack, reads the load balancer
address from the `WebsiteURL` output, then creates the separate website bucket
and uploads the pages. CloudFormation creates or updates RDS, Secrets Manager,
the ALB, security groups, target group, launch template, and Auto Scaling
group. The website bucket is not part of that stack.

The launch template uses `deploy/userdata.sh`. Userdata clones the repository
and records the database host and secret ARN. The app reads the password from
Secrets Manager with boto3 when it starts, creates or verifies the schema, and
starts Gunicorn on port 80.

The script uses region `us-east-1`, stack `sport-equipment-phase2`, GitHub
user `cs390f26`, a bucket named `sport-equipment-phase2-$(whoami)`, and your
current public IP for SSH. Override any of those by setting `REGION`, `STACK`,
`GITHUB_USERNAME`, `BUCKET`, or `SSH_CIDR` before the command.

`deploy/deploy.sh` waits until the stack command finishes, prints the load
balancer address, and then uploads the website. Pushing Python code to GitHub
does not update existing EC2 instances. Userdata runs only when EC2 instances
are newly provisioned. Rerunning the script with an unchanged template does
not automatically replace existing instances.

Read the stack outputs, including the load balancer address:

```bash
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

`deploy/deploy.sh` already does this after the stack finishes. The bucket
stays separate from the API stack. To upload the pages again without updating
the stack, run:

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
`MaxSize=3`. Target tracking uses the ALB's `ALBRequestCountPerTarget` metric
and targets 3,000 requests per target per minute; it scales out as request
volume rises above the target and scales in as volume falls below it, subject
to the configured minimum and maximum. Instances run in two public subnets and
register automatically with the ALB target group. ELB health checks call
`/health`; unhealthy instances are replaced by the ASG.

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

## 6. Delete the website and the API deployment

Run from the repository root:

```bash
bash deploy/teardown.sh
```

This deletes the website bucket first with `deploy/delete_website.sh`, then
deletes the CloudFormation stack and waits until it is gone. The bucket is
separate from the stack, so deleting the stack does not remove the bucket.
Stack deletion removes the ALB, ASG, launch template, EC2 capacity, RDS
instance, secret, security groups, subnets, and VPC.

Use the same `REGION`, `STACK`, and `BUCKET` values you used for
`deploy/deploy.sh`. The defaults match that script.
