moved {
  from = vercel_project_environment_variable.this[15]
  to   = vercel_project_environment_variable.project["PYDANTIC_AI_GATEWAY_API_KEY:preview,production"]
}

moved {
  from = vercel_project_environment_variable.this[16]
  to   = vercel_project_environment_variable.project["MINTLIFY_ASSISTANT_API_KEY:preview,production"]
}

moved {
  from = vercel_project_environment_variable.this[18]
  to   = vercel_project_environment_variable.project["SENTRY_AUTH_TOKEN:preview,production"]
}
