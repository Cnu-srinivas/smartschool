"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { api, configureApiClient, refreshSession } from "@/lib/api-client";
import { clearSessionHint, setSessionHint } from "@/lib/auth/session-hint";
import type { LoginInput, Me, TokenResponse } from "@/features/auth/schemas";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthContextValue {
  status: AuthStatus;
  me: Me | null;
  login: (input: LoginInput) => Promise<Me>;
  logout: () => Promise<void>;
  /** Re-fetch /auth/me (after role or profile changes). */
  reloadMe: () => Promise<void>;
  /** Adopt a TokenResponse returned by another endpoint (e.g. password change). */
  applySession: (response: TokenResponse) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/** Refresh this many seconds before the access token expires. */
const REFRESH_LEEWAY_SECONDS = 60;

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const tokenRef = useRef<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [me, setMe] = useState<Me | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
  }, []);

  const clearSession = useCallback(() => {
    clearTimer();
    tokenRef.current = null;
    clearSessionHint();
    setMe(null);
    setStatus("unauthenticated");
    queryClient.clear();
  }, [clearTimer, queryClient]);

  const applyTokens = useCallback(
    (response: TokenResponse) => {
      tokenRef.current = response.access_token;
      setSessionHint();
      setMe(response.user);
      setStatus("authenticated");
      clearTimer();
      const delayMs = Math.max(response.expires_in - REFRESH_LEEWAY_SECONDS, 10) * 1000;
      timerRef.current = setTimeout(() => {
        // Proactive refresh; failures fall back to the 401 → refresh path.
        refreshSession().catch(() => undefined);
      }, delayMs);
    },
    [clearTimer],
  );

  useEffect(() => {
    configureApiClient({
      getAccessToken: () => tokenRef.current,
      onTokenRefreshed: applyTokens,
      onSessionExpired: clearSession,
    });
  }, [applyTokens, clearSession]);

  // Bootstrap: the access token lives in memory only, so every page load
  // exchanges the httpOnly refresh cookie for a new one.
  useEffect(() => {
    let cancelled = false;
    refreshSession().catch(() => {
      if (!cancelled) {
        tokenRef.current = null;
        clearSessionHint();
        setStatus("unauthenticated");
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => clearTimer, [clearTimer]);

  const login = useCallback(
    async (input: LoginInput) => {
      const response = await api.post<TokenResponse>("/auth/login", input, {
        anonymous: true,
        skipAuthRefresh: true,
      });
      queryClient.clear();
      applyTokens(response);
      return response.user;
    },
    [applyTokens, queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await api.post<void>("/auth/logout", undefined, { skipAuthRefresh: true });
    } catch {
      // Logging out locally is what matters; the server session expires anyway.
    }
    clearSession();
  }, [clearSession]);

  const reloadMe = useCallback(async () => {
    const next = await api.get<Me>("/auth/me");
    setMe(next);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ status, me, login, logout, reloadMe, applySession: applyTokens }),
    [status, me, login, logout, reloadMe, applyTokens],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside <AuthProvider>.");
  return context;
}

/** For components that only render inside an authenticated shell. */
export function useMe(): Me {
  const { me } = useAuth();
  if (!me) throw new Error("useMe() called outside an authenticated layout.");
  return me;
}

export function homePathFor(userType: Me["user_type"]): "/admin" | "/portal" {
  return userType === "staff" ? "/admin" : "/portal";
}

/** Only allow same-app relative redirects (prevents open redirects via ?next=). */
export function safeNextPath(next: string | null | undefined, userType: Me["user_type"]): string {
  const home = homePathFor(userType);
  if (!next || !next.startsWith("/") || next.startsWith("//")) return home;
  return next.startsWith(home) ? next : home;
}
