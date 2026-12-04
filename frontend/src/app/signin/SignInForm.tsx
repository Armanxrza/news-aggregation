"use client";

import Script from "next/script";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { fetchAuthConfig, type AuthConfig } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

type Mode = "signin" | "signup";

interface GoogleCredentialResponse {
  credential?: string;
}

interface GoogleIdentity {
  accounts: {
    id: {
      initialize: (options: {
        client_id: string;
        callback: (response: GoogleCredentialResponse) => void;
      }) => void;
      renderButton: (element: HTMLElement, options: Record<string, string | number>) => void;
    };
  };
}

declare global {
  interface Window {
    google?: GoogleIdentity;
  }
}

/** Only follow same-site paths so a crafted link cannot send people elsewhere. */
function safeNext(value: string | null): string {
  if (value && value.startsWith("/") && !value.startsWith("//") && !value.startsWith("/\\")) return value;
  return "/";
}

const inputClass =
  "w-full border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-foreground";

export function SignInForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const { signIn, signUp, signInWithGoogle } = useAuth();

  const [mode, setMode] = useState<Mode>("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [googleLoaded, setGoogleLoaded] = useState(false);
  const googleButton = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    fetchAuthConfig()
      .then((data) => {
        if (!cancelled) setConfig(data);
      })
      .catch(() => {
        if (!cancelled) setConfig({ google_client_id: null, registration_open: true });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const googleClientId = config?.google_client_id ?? null;
  const registrationOpen = config?.registration_open ?? true;

  useEffect(() => {
    if (!googleClientId || !googleLoaded || !googleButton.current || !window.google) return;
    window.google.accounts.id.initialize({
      client_id: googleClientId,
      callback: async (response) => {
        if (!response.credential) {
          setError("Google did not return a credential.");
          return;
        }
        setBusy(true);
        setError(null);
        try {
          await signInWithGoogle(response.credential);
          router.replace(next);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Google sign-in failed.");
          setBusy(false);
        }
      },
    });
    window.google.accounts.id.renderButton(googleButton.current, {
      theme: "outline",
      size: "large",
      width: 352,
      text: "continue_with",
    });
  }, [googleClientId, googleLoaded, next, router, signInWithGoogle]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "signin") await signIn(email, password);
      else await signUp(email, password, name);
      router.replace(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5 border border-border bg-card p-6">
      {googleClientId ? (
        <Script
          src="https://accounts.google.com/gsi/client"
          strategy="afterInteractive"
          onLoad={() => setGoogleLoaded(true)}
          onReady={() => setGoogleLoaded(true)}
        />
      ) : null}

      <div className="grid grid-cols-2 border border-border text-sm" role="tablist">
        {(["signin", "signup"] as const).map((value) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={mode === value}
            onClick={() => {
              setMode(value);
              setError(null);
            }}
            className={cn(
              "py-2.5",
              mode === value ? "bg-foreground text-background" : "text-foreground/60 hover:text-foreground",
            )}
          >
            {value === "signin" ? "Sign in" : "Create account"}
          </button>
        ))}
      </div>

      {mode === "signup" && !registrationOpen ? (
        <p className="text-sm text-foreground/70">New account registration is closed.</p>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {mode === "signup" ? (
            <label className="block space-y-1.5 text-xs font-medium uppercase tracking-wide text-foreground/55">
              Name
              <input
                id="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
                maxLength={120}
                className={inputClass}
              />
            </label>
          ) : null}
          <label className="block space-y-1.5 text-xs font-medium uppercase tracking-wide text-foreground/55">
            Email
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              className={inputClass}
            />
          </label>
          <label className="block space-y-1.5 text-xs font-medium uppercase tracking-wide text-foreground/55">
            Password
            <input
              id="password"
              type="password"
              required
              minLength={mode === "signup" ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
              className={inputClass}
            />
          </label>
          {mode === "signup" ? (
            <p className="text-xs normal-case text-foreground/50">At least 8 characters.</p>
          ) : null}
          {error ? (
            <p role="alert" className="text-sm text-accent">
              {error}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={busy}
            className="w-full border border-foreground bg-foreground py-2.5 text-sm text-background hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
          </button>
        </form>
      )}

      {googleClientId ? (
        <div className="space-y-3">
          <div className="flex items-center gap-3 text-xs uppercase tracking-wide text-foreground/40">
            <span className="h-px flex-1 bg-border" />
            or
            <span className="h-px flex-1 bg-border" />
          </div>
          <div ref={googleButton} className="flex justify-center" />
        </div>
      ) : null}
    </div>
  );
}
