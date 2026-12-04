"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { getStoredAdminKey, triggerCrawl } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** Crawl-now shortcut. Only admins (account or saved API key) see it. */
export function RefreshFeedButton() {
  const router = useRouter();
  const { user } = useAuth();
  const [hasKey, setHasKey] = useState(false);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState<"idle" | "ok" | "busy" | "error">("idle");

  useEffect(() => {
    setHasKey(getStoredAdminKey().length > 0);
  }, []);

  if (!user?.is_admin && !hasKey) return null;

  async function handleRefresh() {
    setLoading(true);
    setStatus("idle");
    try {
      const res = await triggerCrawl(getStoredAdminKey() || undefined);
      setStatus(res.started === false ? "busy" : "ok");
      setTimeout(() => {
        router.refresh();
        setLoading(false);
      }, 2500);
    } catch {
      setStatus("error");
      setLoading(false);
    }
  }

  const label = loading
    ? "Crawling…"
    : status === "ok"
      ? "Crawl started"
      : status === "busy"
        ? "Already running"
        : status === "error"
          ? "Crawl failed"
          : "Refresh feed";

  return (
    <button
      id="refresh-feed-btn"
      type="button"
      onClick={handleRefresh}
      disabled={loading}
      title="Start a crawl now (admin only)"
      className={`border px-3 py-1.5 text-sm disabled:opacity-60 ${
        status === "error"
          ? "border-accent text-accent"
          : "border-foreground/25 bg-surface text-foreground hover:border-foreground"
      }`}
    >
      {label}
    </button>
  );
}
