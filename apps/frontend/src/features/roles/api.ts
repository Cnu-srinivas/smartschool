import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import type { CatalogModule, Role, RoleCreate, RoleListParams, RoleUpdate } from "./schemas";

export const roleKeys = {
  all: ["roles"] as const,
  lists: () => [...roleKeys.all, "list"] as const,
  list: (params: RoleListParams) => [...roleKeys.lists(), params] as const,
  detail: (id: number) => [...roleKeys.all, "detail", id] as const,
  catalog: () => ["permissions", "catalog"] as const,
};

export const rolesApi = {
  list: (params: RoleListParams) => api.get<Page<Role>>("/roles", { query: { ...params } }),
  get: (id: number) => api.get<Role>(`/roles/${id}`),
  create: (body: RoleCreate) => api.post<Role>("/roles", body),
  update: (id: number, body: RoleUpdate) => api.patch<Role>(`/roles/${id}`, body),
  remove: (id: number) => api.delete(`/roles/${id}`),
  setPermissions: (id: number, permissions: string[]) =>
    api.put<Role>(`/roles/${id}/permissions`, { permissions }),
  catalog: () => api.get<CatalogModule[]>("/permissions"),
};

export function useRoles(params: RoleListParams) {
  return useQuery({
    queryKey: roleKeys.list(params),
    queryFn: () => rolesApi.list(params),
    placeholderData: keepPreviousData,
  });
}

export function useRole(id: number) {
  return useQuery({ queryKey: roleKeys.detail(id), queryFn: () => rolesApi.get(id) });
}

export function usePermissionCatalog() {
  return useQuery({
    queryKey: roleKeys.catalog(),
    queryFn: rolesApi.catalog,
    staleTime: 10 * 60_000,
  });
}

function useOnRoleSaved() {
  const queryClient = useQueryClient();
  return (role: Role) => {
    queryClient.setQueryData(roleKeys.detail(role.id), role);
    void queryClient.invalidateQueries({ queryKey: roleKeys.lists() });
  };
}

export function useCreateRole() {
  const onSaved = useOnRoleSaved();
  return useMutation({ mutationFn: rolesApi.create, onSuccess: onSaved });
}

export function useUpdateRole() {
  const onSaved = useOnRoleSaved();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: RoleUpdate }) => rolesApi.update(id, body),
    onSuccess: onSaved,
  });
}

export function useDeleteRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: rolesApi.remove,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: roleKeys.lists() }),
  });
}

export function useSetRolePermissions(id: number) {
  const onSaved = useOnRoleSaved();
  return useMutation({
    mutationFn: (permissions: string[]) => rolesApi.setPermissions(id, permissions),
    onSuccess: onSaved,
  });
}
