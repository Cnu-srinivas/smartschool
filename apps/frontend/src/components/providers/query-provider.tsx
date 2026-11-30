"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { ReactQueryDevtools } from "@tanstack/react-query-devtools";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { isApiError } from "@/lib/api-client";
import { makeQueryClient } from "@/lib/query-client";

export function QueryProvider({ children }: { children: ReactNode }) {
  const t = useTranslations("errors");
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);

  const [client] = useState(() => {
    const notify = (error: unknown) => {
      const tr = tRef.current;
      if (!isApiError(error)) return void toast.error(tr("generic"));
      if (error.code === "network_error") return void toast.error(tr("network"));
      if (error.isUnauthorized) return void toast.error(tr("session_expired"));
      toast.error(error.message || tr("generic"));
    };
    return makeQueryClient({ onMutationError: notify, onQueryError: notify });
  });

  return (
    <QueryClientProvider client={client}>
      {children}
      {process.env.NODE_ENV === "development" ? (
        <ReactQueryDevtools initialIsOpen={false} buttonPosition="bottom-left" />
      ) : null}
    </QueryClientProvider>
  );
}
