import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Me } from "@/features/auth/schemas";
import { Can, hasAnyPermission, hasPermission } from "@/lib/permissions";

const baseMe: Me = {
  id: 2,
  username: "teacher",
  email: null,
  full_name: "Teacher",
  user_type: "staff",
  role: { id: 3, name: "Teacher", is_superadmin: false },
  permissions: ["student:view", "student_attendance:add"],
  children: [],
  student_id: null,
  staff_id: null,
  academic_year: null,
  must_change_password: false,
};

let currentMe: Me | null = baseMe;
vi.mock("@/lib/auth/auth-provider", () => ({
  useAuth: () => ({ me: currentMe, status: currentMe ? "authenticated" : "unauthenticated" }),
}));

describe("hasPermission", () => {
  it("grants exact resource:action matches only", () => {
    expect(hasPermission(baseMe, "student:view")).toBe(true);
    expect(hasPermission(baseMe, "student:add")).toBe(false);
    expect(hasPermission(baseMe, "role:view")).toBe(false);
  });

  it("lets superadmin bypass every check", () => {
    const superadmin: Me = {
      ...baseMe,
      role: { id: 1, name: "Super Admin", is_superadmin: true },
      permissions: [],
    };
    expect(hasPermission(superadmin, "role:delete")).toBe(true);
  });

  it("denies anonymous users", () => {
    expect(hasPermission(null, "student:view")).toBe(false);
  });

  it("supports any-of checks", () => {
    expect(hasAnyPermission(baseMe, ["role:view", "student:view"])).toBe(true);
    expect(hasAnyPermission(baseMe, ["role:view", "users:view"])).toBe(false);
  });
});

describe("<Can>", () => {
  it("renders children when allowed and the fallback otherwise", () => {
    currentMe = baseMe;
    render(
      <>
        <Can perm="student:view">
          <span>visible</span>
        </Can>
        <Can perm="student:delete" fallback={<span>fallback</span>}>
          <span>hidden</span>
        </Can>
        <Can perm={["student:view", "role:view"]} mode="all">
          <span>needs-all</span>
        </Can>
      </>,
    );
    expect(screen.getByText("visible")).toBeInTheDocument();
    expect(screen.getByText("fallback")).toBeInTheDocument();
    expect(screen.queryByText("hidden")).not.toBeInTheDocument();
    expect(screen.queryByText("needs-all")).not.toBeInTheDocument();
  });
});
