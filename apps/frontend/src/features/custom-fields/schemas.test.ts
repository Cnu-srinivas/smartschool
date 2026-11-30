import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api-client";

import {
  EMPTY_CUSTOM_FIELD,
  customFieldErrors,
  customFieldFormSchema,
  definitionBody,
  formatCustomValue,
  mergeCustomValues,
  splitOptions,
} from "./schemas";

describe("custom field definition form", () => {
  it("sends entity/key/type only on create and only the rules of the type", () => {
    const values = {
      ...EMPTY_CUSTOM_FIELD,
      label: "Shoe size",
      field_type: "number" as const,
      min_value: "20",
      max_value: "",
      min_length: "3", // ignored for numbers
    };
    expect(definitionBody(values, false)).toMatchObject({
      entity: "student",
      field_type: "number",
      label: "Shoe size",
      validation: { min_value: 20 },
      options: [],
    });
    const edit = definitionBody(values, true);
    expect(edit).not.toHaveProperty("entity");
    expect(edit).not.toHaveProperty("field_type");
    expect(edit).not.toHaveProperty("key");
  });

  it("splits options and requires them for select fields", () => {
    expect(splitOptions(" North \n\nSouth\n")).toEqual(["North", "South"]);
    const select = { ...EMPTY_CUSTOM_FIELD, label: "Bus", field_type: "select" as const };
    expect(customFieldFormSchema.safeParse(select).success).toBe(false);
    expect(customFieldFormSchema.safeParse({ ...select, options: "North" }).success).toBe(true);
    expect(definitionBody({ ...select, options: "North\nSouth" }, false).options).toEqual([
      "North",
      "South",
    ]);
  });

  it("validates the key slug", () => {
    const base = { ...EMPTY_CUSTOM_FIELD, label: "X" };
    expect(customFieldFormSchema.safeParse({ ...base, key: "bus_route" }).success).toBe(true);
    expect(customFieldFormSchema.safeParse({ ...base, key: "Bus Route" }).success).toBe(false);
  });
});

describe("custom field values", () => {
  it("formats values for display", () => {
    expect(formatCustomValue(true, "Yes", "No")).toBe("Yes");
    expect(formatCustomValue(["A", "B"], "Yes", "No")).toBe("A, B");
    expect(formatCustomValue(null, "Yes", "No")).toBe("");
    expect(formatCustomValue(12, "Yes", "No")).toBe("12");
  });

  it("keeps undeclared keys and sends cleared values as null", () => {
    expect(mergeCustomValues({ legacy: "x", bus: "North" }, { bus: "", size: 3 })).toEqual({
      legacy: "x",
      bus: null,
      size: 3,
    });
  });

  it("extracts custom_fields.* errors of a 422", () => {
    const error = new ApiError(422, "validation_error", "Some fields are invalid", [
      { loc: ["body", "custom_fields", "bus"], msg: "Choose one of the listed options" },
      { loc: ["body", "religion"], msg: "This field is required" },
    ]);
    expect(customFieldErrors(error)).toEqual({ bus: "Choose one of the listed options" });
    expect(customFieldErrors(new Error("x"))).toEqual({});
  });
});
