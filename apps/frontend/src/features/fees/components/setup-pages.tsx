"use client";

import { feesApi, feesKeys } from "../api";
import type { FeeGroup, FeeType } from "../schemas";
import { NamedCrudPage } from "./named-crud-page";

export function FeeTypesPage() {
  return (
    <NamedCrudPage<FeeType>
      namespace="fees"
      keyPrefix="types"
      withCode
      queryKey={feesKeys.types({})}
      perms={{
        view: "fees_type:view",
        add: "fees_type:add",
        edit: "fees_type:edit",
        delete: "fees_type:delete",
      }}
      list={feesApi.types}
      create={(b) => feesApi.createType(b as never)}
      update={(id, b) => feesApi.updateType(id, b as never)}
      remove={feesApi.deleteType}
      exportFileName="fee-types"
    />
  );
}

export function FeeGroupsPage() {
  return (
    <NamedCrudPage<FeeGroup>
      namespace="fees"
      keyPrefix="groups"
      queryKey={feesKeys.groups({})}
      perms={{
        view: "fees_group:view",
        add: "fees_group:add",
        edit: "fees_group:edit",
        delete: "fees_group:delete",
      }}
      list={feesApi.groups}
      create={(b) => feesApi.createGroup(b as never)}
      update={(id, b) => feesApi.updateGroup(id, b as never)}
      remove={feesApi.deleteGroup}
      exportFileName="fee-groups"
    />
  );
}
