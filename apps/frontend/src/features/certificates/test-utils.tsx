import { useEffect, type ReactNode } from "react";

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { PortalChildProvider } from "@/lib/portal-child";
import { renderWithProviders } from "@/test/render";

interface Credentials {
  username: string;
  password: string;
}

export const ADMIN: Credentials = { username: "admin", password: "admin123" };
export const TEACHER: Credentials = { username: "teacher", password: "teacher123" };
export const STUDENT: Credentials = { username: "student", password: "student123" };
export const PARENT: Credentials = { username: "parent", password: "parent123" };

function SignIn({ username, password, children }: Credentials & { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username, password });
  }, [status, login, username, password]);
  if (status !== "authenticated") return null;
  return <PortalChildProvider>{children}</PortalChildProvider>;
}

/** Renders a component signed in through the MSW auth mocks (admin by default). */
export function renderSignedIn(ui: ReactNode, who: Credentials = ADMIN) {
  return renderWithProviders(
    <AuthProvider>
      <SignIn {...who}>{ui}</SignIn>
    </AuthProvider>,
  );
}
