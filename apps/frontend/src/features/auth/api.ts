import { useMutation } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { MessageResponse } from "@/lib/api-types";
import type {
  ChangePasswordInput,
  ForgotPasswordInput,
  Me,
  ResetPasswordInput,
  TokenResponse,
} from "./schemas";

export const authKeys = {
  all: ["auth"] as const,
  me: () => [...authKeys.all, "me"] as const,
};

export const authApi = {
  me: () => api.get<Me>("/auth/me"),
  forgotPassword: (body: ForgotPasswordInput) =>
    api.post<MessageResponse>("/auth/password/forgot", body, {
      anonymous: true,
      skipAuthRefresh: true,
    }),
  resetPassword: ({ token, new_password }: Pick<ResetPasswordInput, "token" | "new_password">) =>
    api.post<MessageResponse>(
      "/auth/password/reset",
      { token, new_password },
      { anonymous: true, skipAuthRefresh: true },
    ),
  /** Revokes other sessions and returns a fresh TokenResponse (new refresh cookie). */
  changePassword: ({
    current_password,
    new_password,
  }: Pick<ChangePasswordInput, "current_password" | "new_password">) =>
    api.post<TokenResponse>("/auth/password/change", { current_password, new_password }),
};

export function useForgotPassword() {
  return useMutation({ mutationFn: authApi.forgotPassword, meta: { silentError: true } });
}

export function useResetPassword() {
  return useMutation({ mutationFn: authApi.resetPassword, meta: { silentError: true } });
}

export function useChangePassword() {
  return useMutation({ mutationFn: authApi.changePassword, meta: { silentError: true } });
}
