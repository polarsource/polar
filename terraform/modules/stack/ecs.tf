module "ecs_cluster" {
  source = "../ecs_cluster"

  environment = var.name
}
