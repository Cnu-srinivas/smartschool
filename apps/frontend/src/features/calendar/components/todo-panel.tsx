"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { ListTodo, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DateField, TextField, applyServerErrors } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Form } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

import { calendarKeys, useCalendarMutation, useTodos, type TodoApi } from "../api";
import { todoFormSchema, type TodoFormValues, type TodoStatus } from "../schemas";
import { todayIso } from "../utils";

/** Personal to-do list (staff or portal account; only the owner ever sees it). */
export function TodoPanel({
  todoApi,
  canAdd,
  canEdit,
  canDelete,
}: {
  todoApi: TodoApi;
  canAdd: boolean;
  canEdit: boolean;
  canDelete: boolean;
}) {
  const t = useTranslations("calendar");
  const tCommon = useTranslations("common");
  const qc = useQueryClient();
  const [status, setStatus] = useState<TodoStatus>("open");
  const query = useTodos(todoApi, { status, page: 1, size: 50, sort: "due_date" });
  const toggle = useCalendarMutation(({ id, done }: { id: number; done: boolean }) =>
    todoApi.update(id, { is_done: done }),
  );
  const remove = useCalendarMutation((id: number) => todoApi.remove(id));
  const form = useForm<TodoFormValues>({
    resolver: zodResolver(todoFormSchema),
    defaultValues: { title: "", due_date: todayIso() },
  });
  const create = useCalendarMutation((values: TodoFormValues) => todoApi.create(values));

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2 text-base">
          <ListTodo className="size-4" aria-hidden />
          {t("todos.title")}
        </CardTitle>
        <div
          role="group"
          aria-label={t("todos.filter")}
          className="inline-flex rounded-md border p-0.5"
        >
          {(["open", "done", "all"] as const).map((s) => (
            <Button
              key={s}
              size="xs"
              variant={s === status ? "secondary" : "ghost"}
              aria-pressed={s === status}
              onClick={() => setStatus(s)}
            >
              {t(`todos.status.${s}`)}
            </Button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {canAdd ? (
          <Form {...form}>
            <form
              noValidate
              className="grid gap-2"
              onSubmit={form.handleSubmit((values) =>
                create.mutate(values, {
                  onSuccess: () => {
                    toast.success(t("todos.added"));
                    form.reset({ title: "", due_date: values.due_date });
                    void qc.invalidateQueries({ queryKey: calendarKeys.all });
                  },
                  onError: (error) =>
                    applyServerErrors(error, form.setError, ["title", "due_date"]),
                }),
              )}
            >
              <TextField control={form.control} name="title" label={t("todos.new")} required />
              <div className="flex items-end gap-2">
                <DateField
                  control={form.control}
                  name="due_date"
                  label={t("todos.due")}
                  required
                  className="flex-1"
                />
                <Button
                  type="submit"
                  size="icon"
                  aria-label={t("todos.add")}
                  disabled={create.isPending}
                >
                  <Plus aria-hidden />
                </Button>
              </div>
            </form>
          </Form>
        ) : null}
        {query.isPending ? (
          <Skeleton className="h-24 w-full" />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (query.data?.items.length ?? 0) === 0 ? (
          <EmptyState title={t("todos.empty")} />
        ) : (
          <ul className="divide-y">
            {query.data?.items.map((todo) => {
              const id = `todo-${todo.id}`;
              return (
                <li key={todo.id} className="flex items-center gap-2 py-2">
                  <Checkbox
                    id={id}
                    checked={todo.is_done}
                    disabled={!canEdit || toggle.isPending}
                    onCheckedChange={(checked) =>
                      toggle.mutate({ id: todo.id, done: checked === true })
                    }
                  />
                  <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer">
                    <span
                      className={cn(
                        "block truncate text-sm",
                        todo.is_done && "text-muted-foreground line-through",
                      )}
                    >
                      {todo.title}
                    </span>
                    <span
                      className={cn(
                        "block text-xs text-muted-foreground",
                        todo.is_overdue && "font-medium text-destructive",
                      )}
                    >
                      <DateText value={todo.due_date} />
                      {todo.is_overdue ? ` · ${t("todos.overdue")}` : ""}
                    </span>
                  </label>
                  {canDelete ? (
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      aria-label={`${tCommon("delete")}: ${todo.title}`}
                      onClick={() =>
                        remove.mutate(todo.id, {
                          onSuccess: () => toast.success(t("todos.deleted")),
                        })
                      }
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
