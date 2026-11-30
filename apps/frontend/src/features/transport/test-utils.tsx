import { useEffect, type ReactNode } from "react";

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { renderWithProviders } from "@/test/render";

function AsAdmin({ children }: { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username: "admin", password: "admin123" });
  }, [status, login]);
  return status === "authenticated" ? <>{children}</> : null;
}

/** Renders an admin component signed in (through the MSW auth mocks) as the superadmin. */
export function renderAdmin(ui: ReactNode) {
  return renderWithProviders(
    <AuthProvider>
      <AsAdmin>{ui}</AsAdmin>
    </AuthProvider>,
  );
}
