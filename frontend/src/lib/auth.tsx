"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  AUTH_TOKEN_STORAGE,
  fetchCurrentUser,
  loginWithGoogle,
  loginWithPassword,
  registerAccount,
  type AuthSession,
  type AuthUser,
} from "@/lib/api";

interface AuthContextValue {
  user: AuthUser | null;
  /** False until the saved session (if any) has been checked. */
  ready: boolean;
  signIn: (email: string, password: string) => Promise<AuthUser>;
  signUp: (email: string, password: string, name: string) => Promise<AuthUser>;
  signInWithGoogle: (credential: string) => Promise<AuthUser>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const token = localStorage.getItem(AUTH_TOKEN_STORAGE);
    if (!token) {
      setReady(true);
      return;
    }
    fetchCurrentUser(token)
      .then((data) => {
        if (!cancelled) setUser(data.user);
      })
      .catch(() => {
        localStorage.removeItem(AUTH_TOKEN_STORAGE);
      })
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const accept = useCallback((session: AuthSession): AuthUser => {
    localStorage.setItem(AUTH_TOKEN_STORAGE, session.token);
    setUser(session.user);
    return session.user;
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => accept(await loginWithPassword(email, password)),
    [accept],
  );
  const signUp = useCallback(
    async (email: string, password: string, name: string) =>
      accept(await registerAccount(email, password, name)),
    [accept],
  );
  const signInWithGoogle = useCallback(
    async (credential: string) => accept(await loginWithGoogle(credential)),
    [accept],
  );
  const signOut = useCallback(() => {
    localStorage.removeItem(AUTH_TOKEN_STORAGE);
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, ready, signIn, signUp, signInWithGoogle, signOut }),
    [user, ready, signIn, signUp, signInWithGoogle, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
