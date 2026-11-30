import { describe, expect, it } from "vitest";

import { EMPTY_STUDENT } from "./components/student-create-page";
import { studentCreateBody, studentCreateSchema, type StudentCreateValues } from "./schemas";

const valid: StudentCreateValues = {
  ...EMPTY_STUDENT,
  admission_no: "A-1",
  first_name: "Asha",
  gender: "female",
  date_of_birth: "2015-06-01",
  class_section_id: 4,
  guardian: { ...EMPTY_STUDENT.guardian, guardian_name: "Ravi" },
};

describe("studentCreateSchema", () => {
  it("accepts a complete admission", () => {
    expect(studentCreateSchema.safeParse(valid).success).toBe(true);
  });

  it("requires the admission number unless automatic numbering is on", () => {
    const missing = studentCreateSchema.safeParse({ ...valid, admission_no: "" });
    expect(missing.success).toBe(false);
    expect(missing.error?.issues.map((i) => i.path.join("."))).toContain("admission_no");
    expect(
      studentCreateSchema.safeParse({ ...valid, admission_no: "", auto_admission_no: true })
        .success,
    ).toBe(true);
  });

  it("needs a guardian name for a new family, or a family for a sibling", () => {
    const noName = studentCreateSchema.safeParse({ ...valid, guardian: EMPTY_STUDENT.guardian });
    expect(noName.error?.issues.map((i) => i.path.join("."))).toContain("guardian.guardian_name");
    const sibling = studentCreateSchema.safeParse({
      ...valid,
      family_mode: "sibling",
      guardian: EMPTY_STUDENT.guardian,
    });
    expect(sibling.error?.issues.map((i) => i.path.join("."))).toContain("guardian_id");
    expect(
      studentCreateSchema.safeParse({
        ...valid,
        family_mode: "sibling",
        guardian_id: 9,
        guardian: EMPTY_STUDENT.guardian,
      }).success,
    ).toBe(true);
  });

  it("rejects a future date of birth and a bad phone", () => {
    const result = studentCreateSchema.safeParse({
      ...valid,
      date_of_birth: "2999-01-01",
      mobile_no: "abc",
    });
    const paths = result.error?.issues.map((i) => i.path.join("."));
    expect(paths).toEqual(expect.arrayContaining(["date_of_birth", "mobile_no"]));
  });
});

describe("studentCreateBody", () => {
  it("sends null for blanks and either guardian or guardian_id", () => {
    const body = studentCreateBody(valid);
    expect(body.middle_name).toBeNull();
    expect(body.roll_no).toBeNull();
    expect(body.guardian).toMatchObject({ guardian_name: "Ravi", father_name: null });
    expect(body).not.toHaveProperty("guardian_id");
    expect(body).not.toHaveProperty("auto_admission_no");
    const sibling = studentCreateBody({ ...valid, family_mode: "sibling", guardian_id: 7 });
    expect(sibling.guardian_id).toBe(7);
    expect(sibling).not.toHaveProperty("guardian");
  });
});
