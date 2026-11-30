"use client";

import {
  Bold,
  Italic,
  Link as LinkIcon,
  List,
  ListOrdered,
  RemoveFormatting,
  Underline,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";
import type { Control, FieldPath, FieldValues } from "react-hook-form";

import { FieldShell } from "@/components/form";
import { Button } from "@/components/ui/button";
import { FormControl, FormField } from "@/components/ui/form";
import { cn } from "@/lib/utils";

interface RichTextEditorProps {
  value: string;
  onChange: (html: string) => void;
  id?: string;
  disabled?: boolean;
  "aria-label"?: string;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
  className?: string;
}

type Command = { key: string; icon: LucideIcon; run: () => void };

/**
 * Minimal rich-text editor (no dependency): contentEditable + a small toolbar.
 * The output is untrusted HTML; the backend sanitises it with an allowlist.
 */
export function RichTextEditor({
  value,
  onChange,
  id,
  disabled,
  className,
  ...aria
}: RichTextEditorProps) {
  const t = useTranslations("communications");
  const ref = useRef<HTMLDivElement>(null);

  // Sync external value changes (form reset) without clobbering the caret while typing.
  useEffect(() => {
    const el = ref.current;
    if (el && el.innerHTML !== value) el.innerHTML = value;
  }, [value]);

  const emit = () => {
    if (ref.current) onChange(ref.current.innerHTML);
  };

  const exec = (command: string, arg?: string) => {
    ref.current?.focus();
    // execCommand is deprecated but universally supported and fine for a small editor.
    document.execCommand(command, false, arg);
    emit();
  };

  const commands: Command[] = [
    { key: "bold", icon: Bold, run: () => exec("bold") },
    { key: "italic", icon: Italic, run: () => exec("italic") },
    { key: "underline", icon: Underline, run: () => exec("underline") },
    { key: "bullets", icon: List, run: () => exec("insertUnorderedList") },
    { key: "numbers", icon: ListOrdered, run: () => exec("insertOrderedList") },
    {
      key: "link",
      icon: LinkIcon,
      run: () => {
        const url = window.prompt(t("editor_link_prompt"), "https://");
        if (url && /^(https?:|mailto:|tel:|\/)/i.test(url.trim())) exec("createLink", url.trim());
      },
    },
    { key: "clear", icon: RemoveFormatting, run: () => exec("removeFormat") },
  ];

  return (
    <div className={cn("rounded-md border focus-within:ring-2 focus-within:ring-ring", className)}>
      <div
        role="toolbar"
        aria-label={t("editor_toolbar")}
        className="flex flex-wrap gap-0.5 border-b p-1"
      >
        {commands.map(({ key, icon: Icon, run }) => (
          <Button
            key={key}
            type="button"
            variant="ghost"
            size="icon"
            className="size-8"
            disabled={disabled}
            onMouseDown={(e) => e.preventDefault()}
            onClick={run}
            aria-label={t(`editor_${key}`)}
            title={t(`editor_${key}`)}
          >
            <Icon aria-hidden />
          </Button>
        ))}
      </div>
      <div
        ref={ref}
        id={id}
        role="textbox"
        aria-multiline="true"
        contentEditable={!disabled}
        suppressContentEditableWarning
        onInput={emit}
        onBlur={emit}
        className="min-h-40 max-w-none px-3 py-2 text-sm outline-none [&_ol]:list-decimal [&_ol]:ps-6 [&_ul]:list-disc [&_ul]:ps-6"
        {...aria}
      />
    </div>
  );
}

interface RichTextFieldProps<T extends FieldValues, N extends FieldPath<T>> {
  control: Control<T>;
  name: N;
  label: string;
  description?: string;
  required?: boolean;
  disabled?: boolean;
}

/** react-hook-form binding for {@link RichTextEditor}. */
export function RichTextField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
}: RichTextFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field, fieldState }) => (
        <FieldShell label={label} description={description} required={required}>
          <FormControl>
            <RichTextEditor
              value={(field.value as string | undefined) ?? ""}
              onChange={field.onChange}
              disabled={disabled}
              aria-label={label}
              aria-invalid={Boolean(fieldState.error)}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}
