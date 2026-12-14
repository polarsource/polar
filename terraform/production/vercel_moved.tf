moved {
  from = module.vercel.vercel_project_environment_variable.this[19]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_FRONTEND_BASE_URL:production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[20]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_SANDBOX_FRONTEND_BASE_URL:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[21]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_PRODUCT_LINK_BASE_URL:production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[22]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_POSTHOG_HOST:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[23]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_SENTRY_ENABLED:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[24]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_GOOGLE_ANALYTICS_ID:production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[25]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_GITHUB_INSTALLATION_URL:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[26]
  to   = module.vercel.vercel_project_environment_variable.project["NEXT_PUBLIC_STRIPE_KEY:development,preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[28]
  to   = module.vercel.vercel_project_environment_variable.project["ATTIO_API_KEY:preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[29]
  to   = module.vercel.vercel_project_environment_variable.project["ATTIO_STARTUP_LIST_ID:preview,production"]
}

moved {
  from = module.vercel.vercel_project_environment_variable.this[30]
  to   = module.vercel.vercel_project_environment_variable.project["ATTIO_DESIGN_PARTNER_LIST_ID:preview,production"]
}
