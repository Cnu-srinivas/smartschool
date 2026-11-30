"use client";

import { ThemeProvider } from "next-themes";
import { Direction } from "radix-ui";
import type { ReactNode } from "react";

import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { AuthProvider } from "@/lib/auth/auth-provider";

import { QueryProvider } from "./query-provider";

export function AppProviders({ children, dir }: { children: ReactNode; dir: "ltr" | "rtl" }) {
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <Direction.Provider dir={dir}>
        <QueryProvider>
          <AuthProvider>
            <TooltipProvider delayDuration={300}>{children}</TooltipProvider>
          </AuthProvider>
        </QueryProvider>
        <Toaster
          richColors
          closeButton
          dir={dir}
          position={dir === "rtl" ? "bottom-left" : "bottom-right"}
        />
      </Direction.Provider>
    </ThemeProvider>
  );
}
