import { useEffect, type ReactNode } from "react";

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { renderWithProviders } from "@/test/render";

function SignIn({ username, password, children }: Credentials & { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username, password });
  }, [status, login, username, password]);
  return status === "authenticated" ? <>{children}</> : null;
}

interface Credentials {
  username: string;
  password: string;
}

export const ADMIN: Credentials = { username: "admin", password: "admin123" };
export const TEACHER: Credentials = { username: "teacher", password: "teacher123" };

/** Renders an admin component signed in through the MSW auth mocks. */
export function renderSignedIn(ui: ReactNode, who: Credentials = ADMIN) {
  return renderWithProviders(
    <AuthProvider>
      <SignIn {...who}>{ui}</SignIn>
    </AuthProvider>,
  );
}
