import { describe, expect, it } from "vitest";

import { bracesBalanced, flattenMessages, icuArguments, overrideProblem } from "./messages";

describe("translation override checks", () => {
  it("flattens nested namespaces", () => {
    expect(flattenMessages({ items: { users: "Users" }, title: "Menu" })).toEqual({
      "items.users": "Users",
      title: "Menu",
    });
  });

  it("checks braces outside ICU quotes", () => {
    expect(bracesBalanced("Hello {name}")).toBe(true);
    expect(bracesBalanced("{count, plural, one {# item} other {# items}}")).toBe(true);
    expect(bracesBalanced("Use '{' literally")).toBe(true);
    expect(bracesBalanced("Hello {name")).toBe(false);
    expect(bracesBalanced("Hello }")).toBe(false);
  });

  it("finds ICU argument names", () => {
    expect([...icuArguments("{count, plural, one {# by {name}} other {#}}")].sort()).toEqual([
      "count",
      "name",
    ]);
  });

  it("refuses placeholders the code never passes", () => {
    expect(overrideProblem("Hello {name}", "Bonjour {name}")).toBeNull();
    expect(overrideProblem("Hello {name}", "Bonjour")).toBeNull();
    expect(overrideProblem("Hello {name}", "Bonjour {nom}")).toEqual({
      problem: "unknown_arguments",
      names: ["nom"],
    });
    expect(overrideProblem("Hello", "  ")).toEqual({ problem: "empty" });
    expect(overrideProblem("Hello", "Hi {")).toEqual({ problem: "braces" });
  });
});
