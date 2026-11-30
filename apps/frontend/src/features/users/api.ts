import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import type {
  AdminPasswordReset,
  UserAccount,
  UserCreate,
  UserListParams,
  UserUpdate,
} from "./schemas";

export const userKeys = {
  all: ["users"] as const,
  lists: () => [...userKeys.all, "list"] as const,
  list: (params: UserListParams) => [...userKeys.lists(), params] as const,
};

export const usersApi = {
  list: (params: UserListParams) => api.get<Page<UserAccount>>("/users", { query: { ...params } }),
  create: (body: UserCreate) => api.post<UserAccount>("/users", body),
  update: (id: number, body: UserUpdate) => api.patch<UserAccount>(`/users/${id}`, body),
  resetPassword: (id: number, body: AdminPasswordReset) =>
    api.post<void>(`/users/${id}/password`, body),
};

export function useUsers(params: UserListParams) {
  return useQuery({
    queryKey: userKeys.list(params),
    queryFn: () => usersApi.list(params),
    placeholderData: keepPreviousData,
  });
}

export function useUpdateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: UserUpdate }) => usersApi.update(id, body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: userKeys.lists() }),
  });
}

export function useResetUserPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: AdminPasswordReset }) =>
      usersApi.resetPassword(id, body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: userKeys.lists() }),
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: usersApi.create,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: userKeys.lists() }),
  });
}
