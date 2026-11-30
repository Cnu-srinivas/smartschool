import { useEffect, type ReactNode } from "react";

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { PortalChildProvider } from "@/lib/portal-child";
import { renderWithProviders } from "@/test/render";

function SignIn({ username, password, children }: Credentials & { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username, password });
  }, [status, login, username, password]);
  if (status !== "authenticated") return null;
  return <PortalChildProvider>{children}</PortalChildProvider>;
}

interface Credentials {
  username: string;
  password: string;
}

export const PARENT: Credentials = { username: "parent", password: "parent123" };
export const STUDENT: Credentials = { username: "student", password: "student123" };

/** Renders a portal component signed in (through the MSW auth mocks) as a student or parent. */
export function renderPortal(ui: ReactNode, who: Credentials = PARENT) {
  return renderWithProviders(
    <AuthProvider>
      <SignIn {...who}>{ui}</SignIn>
    </AuthProvider>,
  );
}
