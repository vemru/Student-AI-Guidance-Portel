variable "aws_region" {
  description = "AWS region for resources"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Project name tag prefix"
  type        = string
  default     = "student-ai-portal"
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "prod"
}

variable "vpc_cidr" {
  description = "VPC CIDR block"
  type        = string
  default     = "10.0.0.0/16"
}

variable "enable_nat_gateway" {
  description = "Enable NAT Gateway for private subnets (costs money on real AWS, disabled by default)"
  type        = bool
  default     = false
}

variable "instance_type" {
  description = "EC2 instance type"
  type        = string
  default     = "t3.micro"
}

variable "ami_id" {
  description = "Explicit AMI ID (overrides data lookup, useful for LocalStack testing)"
  type        = string
  default     = ""
}

variable "ssh_allowed_cidr" {
  description = "CIDR block permitted to SSH into EC2 (restricted to one /32 by default)"
  type        = string
  default     = "203.0.113.10/32"
}

variable "portal_repo_url" {
  description = "Git clone URL for Student AI Guidance Portal"
  type        = string
  default     = "https://github.com/vemru/Student-AI-Guidance-Portel.git"
}
