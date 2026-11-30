import { z } from "zod";

import { PASSWORD_MIN_LENGTH, type UserType } from "@/features/auth/schemas";
import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/users/schemas.py */

export interface UserAccount {
  id: number;
  username: string;
  email: string | null;
  /** From the linked staff/student/guardian record (falls back to the username). */
  full_name: string;
  user_type: UserType;
  role: { id: number; name: string; is_superadmin: boolean } | null;
  staff_id: number | null;
  student_id: number | null;
  guardian_id: number | null;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string;
}

/** Sortable: username, created_at, last_login_at, id. */
export interface UserListParams extends ListParams {
  user_type?: UserType;
  role_id?: number;
  is_active?: boolean;
}

export const resetPasswordFormSchema = z
  .object({
    new_password: z.string().min(PASSWORD_MIN_LENGTH, "password_min").max(128, "too_long"),
    confirm_password: z.string().min(1, "required"),
    must_change_password: z.boolean(),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "passwords_mismatch",
  });
export type ResetPasswordFormValues = z.infer<typeof resetPasswordFormSchema>;

/** POST /users/{id}/password body. */
export interface AdminPasswordReset {
  new_password: string;
  must_change_password: boolean;
}

/** PATCH /users/{id} body. */
export interface UserUpdate {
  email?: string | null;
  role_id?: number | null;
  staff_id?: number | null;
  is_active?: boolean;
}

/** POST /users body (staff login account). */
export interface UserCreate {
  username: string;
  email?: string | null;
  password: string;
  role_id: number;
  staff_id?: number | null;
  must_change_password: boolean;
}

export const createUserFormSchema = z
  .object({
    username: z
      .string()
      .trim()
      .regex(/^[A-Za-z0-9][A-Za-z0-9._@-]{2,99}$/, "invalid_username"),
    email: z.union([z.literal(""), z.email("invalid_email")]),
    password: z.string().min(PASSWORD_MIN_LENGTH, "password_min").max(128, "too_long"),
    confirm_password: z.string().min(1, "required"),
    role_id: z.number().nullable(),
    must_change_password: z.boolean(),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ["confirm_password"],
    message: "passwords_mismatch",
  });
export type CreateUserFormValues = z.infer<typeof createUserFormSchema>;

export const changeRoleFormSchema = z.object({
  role_id: z.number().nullable(),
});
export type ChangeRoleFormValues = z.infer<typeof changeRoleFormSchema>;

/** GET /roles/options item (role:view or user_account:view). */
export interface RoleOptionItem {
  id: number;
  name: string;
  is_superadmin: boolean;
}
