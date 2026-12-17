'use client'

import { useLogout } from '@/hooks/auth'
import { Button } from '@polar-sh/orbit'

export const SignOutButton = ({ returnTo }: { returnTo: string }) => {
  const logout = useLogout(returnTo)
  return (
    <Button size="lg" fullWidth onClick={logout}>
      Sign out
    </Button>
  )
}
