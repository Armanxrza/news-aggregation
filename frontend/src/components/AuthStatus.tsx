"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";

export function AuthStatus() {
  const { user, ready, signOut } = useAuth();

  if (!ready) return <span className="h-8 w-20" aria-hidden="true" />;

  if (!user) {
    return (
      <Link
        href="/signin"
        className="border border-foreground px-3 py-1.5 text-sm text-foreground hover:bg-foreground hover:text-background"
      >
        Sign in
      </Link>
    );
  }

  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="max-w-[10rem] truncate text-foreground/80" title={user.email}>
        {user.name}
      </span>
      {user.is_admin ? (
        <span className="border border-accent px-1.5 py-0.5 text-[0.65rem] font-semibold uppercase tracking-wide text-accent">
          Admin
        </span>
      ) : null}
      <button
        type="button"
        onClick={signOut}
        className="text-foreground/60 underline underline-offset-4 hover:text-foreground"
      >
        Sign out
      </button>
    </div>
  );
}
