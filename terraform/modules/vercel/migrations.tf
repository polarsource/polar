# The native Sentry integration owns the variables at indices 0, 1, 4 and 18.
# Move all other instances before forgetting the old resource.
removed {
  from = vercel_project_environment_variable.this

  lifecycle {
    destroy = false
  }
}

moved {
  from = vercel_project_environment_variable.this[2]
  to   = vercel_project_environment_variable.managed[0]
}

moved {
  from = vercel_project_environment_variable.this[3]
  to   = vercel_project_environment_variable.managed[1]
}

moved {
  from = vercel_project_environment_variable.this[5]
  to   = vercel_project_environment_variable.managed[2]
}

moved {
  from = vercel_project_environment_variable.this[6]
  to   = vercel_project_environment_variable.managed[3]
}

moved {
  from = vercel_project_environment_variable.this[7]
  to   = vercel_project_environment_variable.managed[4]
}

moved {
  from = vercel_project_environment_variable.this[8]
  to   = vercel_project_environment_variable.managed[5]
}

moved {
  from = vercel_project_environment_variable.this[9]
  to   = vercel_project_environment_variable.managed[6]
}

moved {
  from = vercel_project_environment_variable.this[10]
  to   = vercel_project_environment_variable.managed[7]
}

moved {
  from = vercel_project_environment_variable.this[11]
  to   = vercel_project_environment_variable.managed[8]
}

moved {
  from = vercel_project_environment_variable.this[12]
  to   = vercel_project_environment_variable.managed[9]
}

moved {
  from = vercel_project_environment_variable.this[13]
  to   = vercel_project_environment_variable.managed[10]
}

moved {
  from = vercel_project_environment_variable.this[14]
  to   = vercel_project_environment_variable.managed[11]
}

moved {
  from = vercel_project_environment_variable.this[15]
  to   = vercel_project_environment_variable.managed[12]
}

moved {
  from = vercel_project_environment_variable.this[16]
  to   = vercel_project_environment_variable.managed[13]
}

moved {
  from = vercel_project_environment_variable.this[17]
  to   = vercel_project_environment_variable.managed[14]
}

moved {
  from = vercel_project_environment_variable.this[19]
  to   = vercel_project_environment_variable.managed[15]
}

moved {
  from = vercel_project_environment_variable.this[20]
  to   = vercel_project_environment_variable.managed[16]
}

moved {
  from = vercel_project_environment_variable.this[21]
  to   = vercel_project_environment_variable.managed[17]
}

moved {
  from = vercel_project_environment_variable.this[22]
  to   = vercel_project_environment_variable.managed[18]
}

moved {
  from = vercel_project_environment_variable.this[23]
  to   = vercel_project_environment_variable.managed[19]
}

moved {
  from = vercel_project_environment_variable.this[24]
  to   = vercel_project_environment_variable.managed[20]
}

moved {
  from = vercel_project_environment_variable.this[25]
  to   = vercel_project_environment_variable.managed[21]
}

moved {
  from = vercel_project_environment_variable.this[26]
  to   = vercel_project_environment_variable.managed[22]
}

moved {
  from = vercel_project_environment_variable.this[27]
  to   = vercel_project_environment_variable.managed[23]
}

moved {
  from = vercel_project_environment_variable.this[28]
  to   = vercel_project_environment_variable.managed[24]
}

moved {
  from = vercel_project_environment_variable.this[29]
  to   = vercel_project_environment_variable.managed[25]
}

moved {
  from = vercel_project_environment_variable.this[30]
  to   = vercel_project_environment_variable.managed[26]
}
