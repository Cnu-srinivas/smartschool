import { describe, expect, it } from "vitest";

import { NAVIGATION } from "@/config/navigation";
import { MODULES, RESOURCES, type PermissionKey } from "@/config/resources";
import { filterNavigation, findActiveNav } from "@/lib/navigation";
import en from "@/messages/en.json";

const allModules = () => true;

describe("navigation config", () => {
  it("uses unique item keys and hrefs with labels for every item", () => {
    const items = NAVIGATION.flatMap((g) => g.items);
    expect(new Set(items.map((i) => i.key)).size).toBe(items.length);
    expect(new Set(items.map((i) => i.href)).size).toBe(items.length);
    const labels = en.nav.items as Record<string, string>;
    for (const item of items) expect(labels[item.key], item.key).toBeTruthy();
    for (const group of NAVIGATION)
      expect((en.nav.groups as Record<string, string>)[group.key]).toBeTruthy();
  });

  it("only references permissions and modules from the backend catalog", () => {
    for (const group of NAVIGATION) {
      if (group.module) expect(MODULES).toContain(group.module);
      for (const item of group.items) {
        if (item.module) expect(MODULES).toContain(item.module);
        const perms =
          item.permission === undefined
            ? []
            : typeof item.permission === "string"
              ? [item.permission]
              : item.permission;
        for (const perm of perms) {
          const [resource, action] = perm.split(":") as [keyof typeof RESOURCES, string];
          expect(RESOURCES[resource], perm).toBeDefined();
          expect(RESOURCES[resource].actions as readonly string[]).toContain(action);
        }
      }
    }
  });
});

describe("filterNavigation", () => {
  it("keeps only permitted items and drops empty groups", () => {
    const granted = new Set<PermissionKey>(["role:view", "student:view", "disable_student:view"]);
    const groups = filterNavigation({
      can: (p) => granted.has(p),
      isModuleEnabled: allModules,
      attendanceMode: "daily",
    });
    const keys = groups.flatMap((g) => g.items.map((i) => i.key));
    expect(keys).toContain("roles_permissions");
    expect(keys).toContain("student_details");
    expect(keys).toContain("disabled_students");
    expect(keys).not.toContain("users");
    expect(keys).not.toContain("multi_class_students");
    expect(groups.map((g) => g.key)).not.toContain("library");
  });

  it("hides items of disabled modules, including cross-module report items", () => {
    const groups = filterNavigation({
      can: () => true,
      isModuleEnabled: (m) => m !== "library",
      attendanceMode: "daily",
    });
    const keys = groups.flatMap((g) => g.items.map((i) => i.key));
    expect(groups.map((g) => g.key)).not.toContain("library");
    expect(keys).not.toContain("report_library");
    expect(keys).toContain("report_finance");
  });

  it("switches attendance items with the attendance mode", () => {
    const period = filterNavigation({
      can: () => true,
      isModuleEnabled: allModules,
      attendanceMode: "period",
    });
    const keys = period.flatMap((g) => g.items.map((i) => i.key));
    expect(keys).toContain("period_attendance");
    expect(keys).not.toContain("student_attendance");
  });
});

describe("findActiveNav", () => {
  it("matches the longest href prefix", () => {
    expect(findActiveNav("/admin/settings/roles/5").item?.key).toBe("roles_permissions");
    expect(findActiveNav("/admin/settings").item?.key).toBe("general_settings");
    expect(findActiveNav("/admin/students/new").item?.key).toBe("student_admission");
    expect(findActiveNav("/admin/unknown").item).toBeNull();
  });
});
