moved {
  from = module.vercel.vercel_project_environment_variable.this[19]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_FRONTEND_BASE_URL:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[20]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_ENVIRONMENT:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[21]
  to   = module.vercel.vercel_project_environment_variable.project["POLAR_AUTH_COOKIE_KEY:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[22]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_PRODUCT_LINK_BASE_URL:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[23]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_STRIPE_KEY:development,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[24]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_STRIPE_KEY:preview"]
}
