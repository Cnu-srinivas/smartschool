import { z } from "zod";

/* ----------------------------- API response types ---------------------------- */

export const permissionActions = ["view", "add", "edit", "delete"] as const;
export type PermissionAction = (typeof permissionActions)[number];

export const userTypeSchema = z.enum(["staff", "student", "parent"]);
export type UserType = z.infer<typeof userTypeSchema>;

export const meRoleSchema = z.object({
  id: z.number(),
  name: z.string(),
  is_superadmin: z.boolean(),
});

export const meChildSchema = z.object({
  student_id: z.number(),
  full_name: z.string(),
  class_section_label: z.string().nullable(),
  enrollment_id: z.number().nullable(),
});
export type MeChild = z.infer<typeof meChildSchema>;

export const meSchema = z.object({
  id: z.number(),
  username: z.string(),
  email: z.string().nullable(),
  full_name: z.string(),
  user_type: userTypeSchema,
  role: meRoleSchema.nullable(),
  /** "resource:action" strings, e.g. "students:view". */
  permissions: z.array(z.string()),
  children: z.array(meChildSchema).default([]),
  student_id: z.number().nullable().default(null),
  /** Linked staff record (staff accounts only; null when the account has no staff row). */
  staff_id: z.number().nullable().default(null),
  academic_year: z.object({ id: z.number(), name: z.string() }).nullable(),
  /** Set after an admin reset or on first login: the UI forces a password change. */
  must_change_password: z.boolean().default(false),
});
export type Me = z.infer<typeof meSchema>;

export const tokenResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.literal("bearer"),
  expires_in: z.number(),
  user: meSchema,
});
export type TokenResponse = z.infer<typeof tokenResponseSchema>;

/* --------------------------------- Form inputs -------------------------------- */
/* Error messages are i18n keys under the `validation` namespace (see FormMessage). */

export const loginSchema = z.object({
  username: z.string().trim().min(1, "required"),
  password: z.string().min(1, "required"),
});
export type LoginInput = z.infer<typeof loginSchema>;

export const forgotPasswordSchema = z.object({
  email_or_username: z.string().trim().min(1, "required"),
});
export type ForgotPasswordInput = z.infer<typeof forgotPasswordSchema>;

export const PASSWORD_MIN_LENGTH = 8;

const newPasswordField = z.string().min(PASSWORD_MIN_LENGTH, "password_min").max(128, "too_long");

export const resetPasswordSchema = z
  .object({
    token: z.string().min(1, "required"),
    new_password: newPasswordField,
    confirm_password: z.string().min(1, "required"),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "passwords_mismatch",
  });
export type ResetPasswordInput = z.infer<typeof resetPasswordSchema>;

export const changePasswordSchema = z
  .object({
    current_password: z.string().min(1, "required"),
    new_password: newPasswordField,
    confirm_password: z.string().min(1, "required"),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "passwords_mismatch",
  })
  .refine((v) => v.new_password !== v.current_password, {
    path: ["new_password"],
    message: "password_same_as_current",
  });
export type ChangePasswordInput = z.infer<typeof changePasswordSchema>;
