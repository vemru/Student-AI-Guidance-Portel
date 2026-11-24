# Student AI Guidance Portal — AWS Terraform Infrastructure

Infrastructure as Code for deploying the Student AI Guidance Portal on AWS.

## Architecture

- **VPC**: 2-AZ network (`10.0.0.0/16`) in `ap-south-1` (Mumbai).
- **Subnets**: 2 Public subnets (`10.0.1.0/24`, `10.0.2.0/24`), 2 Private subnets (`10.0.10.0/24`, `10.0.20.0/24`).
- **EC2**: `t3.micro` instance running Docker and the Portal container stack (`https://github.com/vemru/Student-AI-Guidance-Portel.git`).
- **Security**: Security group allowing HTTP port 8000 (app), port 80 (web), and SSH restricted to a single `/32` IP.
- **S3**: Private, versioned, AES-256 encrypted storage bucket with public access blocked.
- **IAM**: Least-privilege instance profile granting read/write access to the specific S3 bucket and CloudWatch log group.
- **Monitoring**: CloudWatch Log Group (`retention_in_days = 7`), CPUUtilization high alarm (80%), and CloudWatch Dashboard.
- **Cost**: NAT Gateway is disabled by default (`enable_nat_gateway = false`) to maintain ₹0 baseline cost when running locally.

## LocalStack Testing Mode

LocalStack Community simulates AWS services locally on port `4566`.

### LocalStack Limitations
- **EC2**: Emulated via LocalStack mock engine. The EC2 instance user-data script does **not** actually provision a real Linux kernel VM or run Docker compose inside LocalStack Community; `/health` is not live on an AWS endpoint.
- **CloudWatch Dashboards**: LocalStack Community provides basic mock responses for CloudWatch Dashboards and Metric Alarms; complex AWS-managed metric polling is only in LocalStack Pro.

### Running with LocalStack
1. Start LocalStack:
   ```bash
   podman-compose -f localstack/docker-compose.yml up -d
   ```
2. Apply with LocalStack provider override:
   ```bash
   terraform init
   terraform apply -var-file=localstack/localstack.tfvars
   ```
3. Destroy when done:
   ```bash
   terraform destroy -var-file=localstack/localstack.tfvars
   podman-compose -f localstack/docker-compose.yml down
   ```
