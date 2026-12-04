"use client";

import Link from "next/link";
import { useState, useEffect, useCallback, type FormEvent } from "react";
import {
  API_BASE,
  ADMIN_KEY_STORAGE,
  createSource,
  deleteSource,
  fetchAutoCrawl,
  fetchCrawlRuns,
  fetchSources,
  fetchStats,
  mergeStories,
  splitStory,
  moveArticle,
  correctStoryMetadata,
  correctArticleStance,
  getStoredAdminKey,
  resetDatabase,
  setStoredAdminKey,
  triggerCrawl,
  triggerRecluster,
  updateAutoCrawl,
  updateSource,
  type AutoCrawlStatus,
  type CrawlRunDTO,
  type SourceDTO,
  type StatsDTO,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, formatTimeAgo } from "@/lib/utils";

const AUTO_CRAWL_INTERVALS = [5, 10, 15, 30, 60, 180, 360, 720, 1440];

function intervalLabel(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  if (minutes === 60) return "1 hour";
  if (minutes < 1440) return `${minutes / 60} hours`;
  return "24 hours";
}

const fieldClass =
  "w-full border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-foreground";

type ToastType = "success" | "error" | "info";
interface ToastMsg {
  id: number;
  type: ToastType;
  text: string;
}

function Toast({ msg, onDismiss }: { msg: ToastMsg; onDismiss: () => void }) {
  useEffect(() => {
    const t = setTimeout(onDismiss, 4500);
    return () => clearTimeout(t);
  }, [onDismiss]);
  return (
    <div
      className={cn(
        "flex items-start gap-3 border bg-surface px-3 py-2 text-sm",
        msg.type === "error" ? "border-accent text-accent" : "border-foreground/20 text-foreground",
      )}
    >
      <span>{msg.text}</span>
      <button type="button" onClick={onDismiss} className="ml-auto text-xs text-foreground/50 hover:text-foreground">
        Close
      </button>
    </div>
  );
}

export default function AdminPanel() {
  const { user, ready: authReady } = useAuth();
  const [adminKey, setAdminKey] = useState("");
  const [autoCrawl, setAutoCrawl] = useState<AutoCrawlStatus | null>(null);
  const [statusTime, setStatusTime] = useState(0);
  const [autoCrawlBusy, setAutoCrawlBusy] = useState(false);
  const [reclusterBusy, setReclusterBusy] = useState(false);
  const [sources, setSources] = useState<SourceDTO[]>([]);
  const [stats, setStats] = useState<StatsDTO | null>(null);
  const [crawlRuns, setCrawlRuns] = useState<CrawlRunDTO[]>([]);
  const [toasts, setToasts] = useState<ToastMsg[]>([]);
  const [toastCounter, setToastCounter] = useState(0);

  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [rss, setRss] = useState("");
  const [language, setLanguage] = useState("en");

  const [formLoading, setFormLoading] = useState(false);
  const [crawlState, setCrawlState] = useState<"idle" | "running" | "done" | "error">("idle");
  const [resetLoading, setResetLoading] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [mergeSourceId, setMergeSourceId] = useState("");
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [splitStoryId, setSplitStoryId] = useState("");
  const [splitArticleIds, setSplitArticleIds] = useState("");
  const [moveArticleId, setMoveArticleId] = useState("");
  const [moveTargetId, setMoveTargetId] = useState("");
  const [correctStoryId, setCorrectStoryId] = useState("");
  const [correctHeadline, setCorrectHeadline] = useState("");
  const [correctSummary, setCorrectSummary] = useState("");
  const [correctArticleId, setCorrectArticleId] = useState("");
  const [correctStance, setCorrectStance] = useState<"government_critical" | "government_neutral" | "government_supportive">("government_neutral");
  const [correctionEvidence, setCorrectionEvidence] = useState("");
  const [correctionNote, setCorrectionNote] = useState("");

  useEffect(() => {
    setAdminKey(getStoredAdminKey());
  }, []);

  const toast = useCallback(
    (type: ToastType, text: string) => {
      const id = toastCounter + 1;
      setToastCounter(id);
      setToasts((prev) => [...prev, { id, type, text }]);
    },
    [toastCounter],
  );

  const dismissToast = (id: number) => setToasts((prev) => prev.filter((t) => t.id !== id));

  const refreshData = useCallback(async () => {
    try {
      const [src, st, runs] = await Promise.all([
        fetchSources(),
        fetchStats(),
        fetchCrawlRuns(15),
      ]);
      setSources(src);
      setStats(st);
      setCrawlRuns(runs);
    } catch {
      toast("error", "Could not connect to the backend.");
    }
  }, [toast]);

  useEffect(() => {
    refreshData();
  }, [refreshData]);

  // Admin access comes from a signed-in admin account or a saved API key.
  const canAdmin = Boolean(user?.is_admin) || adminKey.trim().length > 0;

  const refreshAutoCrawl = useCallback(async () => {
    if (!canAdmin) {
      setAutoCrawl(null);
      return;
    }
    try {
      setAutoCrawl(await fetchAutoCrawl(adminKey.trim() || undefined));
      setStatusTime(Date.now());
    } catch {
      setAutoCrawl(null);
    }
  }, [canAdmin, adminKey]);

  useEffect(() => {
    if (!authReady) return;
    void refreshAutoCrawl();
    // Poll so the running state and next-run time stay current.
    const timer = setInterval(() => void refreshAutoCrawl(), 10000);
    return () => clearInterval(timer);
  }, [authReady, refreshAutoCrawl]);

  const changeAutoCrawl = async (payload: { enabled?: boolean; interval_minutes?: number }) => {
    setAutoCrawlBusy(true);
    try {
      const next = await updateAutoCrawl(payload, adminKey.trim() || undefined);
      setAutoCrawl(next);
      setStatusTime(Date.now());
      if (payload.enabled !== undefined) {
        toast("success", payload.enabled ? "Auto crawl is on." : "Auto crawl is off.");
      }
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Could not update auto crawl.");
    } finally {
      setAutoCrawlBusy(false);
    }
  };

  const handleRecluster = async () => {
    if (
      !window.confirm(
        "Re-cluster all stories?\n\nEvery story is rebuilt from the stored articles using the current matching rules. Manual merges and splits are not preserved.",
      )
    ) {
      return;
    }
    setReclusterBusy(true);
    try {
      const res = await triggerRecluster(adminKey.trim() || undefined);
      toast("success", res.message);
      setTimeout(refreshData, 5000);
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Re-cluster failed.");
    } finally {
      setReclusterBusy(false);
    }
  };

  function saveAdminKey() {
    setStoredAdminKey(adminKey);
    toast("success", "Admin key saved to localStorage.");
  }

  const handleAddSource = async (e: FormEvent) => {
    e.preventDefault();
    setFormLoading(true);
    try {
      await createSource(
        {
          name,
          domain: domain.replace(/^https?:\/\//, "").replace(/\/$/, ""),
          rss_url: rss || null,
          language,
        },
        adminKey,
      );
      toast("success", `"${name}" added.`);
      setName("");
      setDomain("");
      setRss("");
      setLanguage("en");
      refreshData();
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Failed to add source.");
    } finally {
      setFormLoading(false);
    }
  };

  const handleDelete = async (id: number, sourceName: string) => {
    if (!confirm(`Remove "${sourceName}"?`)) return;
    setDeletingId(id);
    try {
      await deleteSource(id, adminKey);
      toast("success", `"${sourceName}" removed or deactivated.`);
      refreshData();
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setDeletingId(null);
    }
  };

  const toggleActive = async (source: SourceDTO) => {
    try {
      await updateSource(source.id, { is_active: !source.is_active }, adminKey);
      toast("info", `${source.name} is now ${source.is_active ? "inactive" : "active"}.`);
      refreshData();
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Update failed.");
    }
  };

  const handleCrawl = async () => {
    if (!canAdmin) {
      toast("error", "Sign in as an admin or save an admin API key first.");
      return;
    }
    setCrawlState("running");
    try {
      const res = await triggerCrawl(adminKey.trim() || undefined);
      setCrawlState("done");
      toast(res.started === false ? "info" : "success", res.message);
      setTimeout(refreshData, 3000);
      setTimeout(() => void refreshAutoCrawl(), 1000);
    } catch (err: unknown) {
      setCrawlState("error");
      toast("error", err instanceof Error ? err.message : "Crawl failed.");
    } finally {
      setTimeout(() => setCrawlState("idle"), 5000);
    }
  };

  const handleResetDb = async () => {
    if (
      !window.confirm(
        "⚠️ Reset Database?\n\nThis will wipe all existing articles, stories, claims, and crawl history, and re-seed clean sources and demo stories from scratch.",
      )
    ) {
      return;
    }
    setResetLoading(true);
    try {
      const res = await resetDatabase(adminKey || undefined);
      toast("success", `Database reset successfully! (${res.sources_seeded} sources seeded)`);
      refreshData();
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Failed to reset database.");
    } finally {
      setResetLoading(false);
    }
  };

  const handleCorrection = async (operation: () => Promise<unknown>, success: string) => {
    try {
      await operation();
      toast("success", success);
      setCorrectionNote("");
      refreshData();
    } catch (err: unknown) {
      toast("error", err instanceof Error ? err.message : "Correction failed.");
    }
  };

  const figures: { label: string; value: number | string }[] = [
    { label: "Stories", value: stats?.total_stories ?? "—" },
    { label: "Articles", value: stats?.total_articles ?? "—" },
    { label: "Sources", value: stats?.total_sources ?? "—" },
    { label: "Active", value: stats?.active_sources ?? "—" },
    { label: "Nepali", value: stats?.nepali_sources ?? "—" },
    { label: "Claims", value: stats?.claims ?? "—" },
  ];

  return (
    <div className="space-y-8 pb-12">
      <div className="fixed bottom-6 right-6 z-50 flex w-80 flex-col gap-2">
        {toasts.map((msg) => (
          <Toast key={msg.id} msg={msg} onDismiss={() => dismissToast(msg.id)} />
        ))}
      </div>

      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foreground/20 pb-4">
        <div>
          <h1 className="font-serif text-3xl font-semibold">Admin</h1>
          <p className="mt-1 text-sm text-foreground/60">Sources, crawls, and diagnostics</p>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <button
            type="button"
            onClick={handleResetDb}
            disabled={resetLoading}
            className="text-sm text-accent underline decoration-accent/40 underline-offset-4 disabled:opacity-50"
          >
            {resetLoading ? "Resetting…" : "Reset database"}
          </button>
          <button
            type="button"
            onClick={() => void changeAutoCrawl({ enabled: !autoCrawl?.enabled })}
            disabled={!autoCrawl || autoCrawlBusy}
            aria-pressed={autoCrawl?.enabled ?? false}
            title={canAdmin ? "Crawl all feeds on a schedule" : "Sign in as an admin to use auto crawl"}
            className={cn(
              "border px-4 py-2 text-sm disabled:opacity-50",
              autoCrawl?.enabled
                ? "border-foreground bg-foreground text-background"
                : "border-foreground text-foreground hover:bg-foreground hover:text-background",
            )}
          >
            {autoCrawl?.enabled ? "Auto crawl: ON" : "Auto crawl: OFF"}
          </button>
          <button
            type="button"
            onClick={handleCrawl}
            disabled={crawlState === "running"}
            className={cn(
              "px-4 py-2 text-sm disabled:opacity-60",
              crawlState === "idle"
                ? "bg-accent text-background hover:bg-accent/90"
                : crawlState === "error"
                  ? "border border-accent text-accent"
                  : "border border-foreground text-foreground",
            )}
          >
            {crawlState === "running" ? "Crawling…" : crawlState === "done" ? "Crawl started" : "Run crawler"}
          </button>
        </div>
      </header>

      <section className="space-y-3 border border-border bg-surface p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">Auto crawl</h2>
            <p className="mt-1 max-w-xl text-xs text-foreground/55">
              Fetches every active feed on a schedule and groups matching coverage into stories. Only
              stories reported by 3 or more outlets appear on the public feed.
            </p>
          </div>
          {autoCrawl && (
            <span
              className={cn(
                "border px-2 py-1 text-xs font-semibold uppercase tracking-wide",
                autoCrawl.running ? "border-accent text-accent" : "border-foreground/25 text-foreground/60",
              )}
            >
              {autoCrawl.running ? `Running: ${autoCrawl.job ?? "job"}` : autoCrawl.enabled ? "Scheduled" : "Off"}
            </span>
          )}
        </div>

        {!canAdmin ? (
          <p className="text-sm text-foreground/65">
            <Link href="/signin?next=/admin" className="underline underline-offset-4">
              Sign in as an admin
            </Link>{" "}
            or save the admin API key below to control auto crawl.
          </p>
        ) : !autoCrawl ? (
          <p className="text-sm text-foreground/55">Loading auto crawl status…</p>
        ) : (
          <div className="flex flex-wrap items-end gap-x-6 gap-y-3 text-sm">
            <label className="space-y-1">
              <span className="block text-xs font-semibold uppercase tracking-wide text-foreground/50">Every</span>
              <select
                value={autoCrawl.interval_minutes}
                disabled={autoCrawlBusy}
                onChange={(e) => void changeAutoCrawl({ interval_minutes: Number(e.target.value) })}
                className={cn(fieldClass, "w-auto")}
              >
                {AUTO_CRAWL_INTERVALS.filter((m) => m >= autoCrawl.min_interval_minutes).map((m) => (
                  <option key={m} value={m}>
                    {intervalLabel(m)}
                  </option>
                ))}
              </select>
            </label>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs">
              <dt className="text-foreground/50">Last run</dt>
              <dd>{autoCrawl.last_run_at ? formatTimeAgo(autoCrawl.last_run_at) : "Never"}</dd>
              <dt className="text-foreground/50">Next run</dt>
              <dd>
                {autoCrawl.enabled
                  ? autoCrawl.next_run_at && new Date(autoCrawl.next_run_at).getTime() > statusTime
                    ? `in ${Math.max(1, Math.round((new Date(autoCrawl.next_run_at).getTime() - statusTime) / 60000))} min`
                    : "next check"
                  : "—"}
              </dd>
              <dt className="text-foreground/50">Last result</dt>
              <dd>
                {autoCrawl.last_crawl
                  ? `${autoCrawl.last_crawl.status ?? "—"} · ${autoCrawl.last_crawl.articles_new ?? 0} new`
                  : "—"}
              </dd>
            </dl>
            <button
              type="button"
              onClick={handleRecluster}
              disabled={reclusterBusy || autoCrawl.running}
              title="Rebuild all stories from stored articles with the current matching rules"
              className="border border-foreground px-3 py-1.5 text-xs font-semibold hover:bg-foreground hover:text-background disabled:opacity-50"
            >
              {reclusterBusy ? "Starting…" : "Re-cluster stories"}
            </button>
          </div>
        )}
        <p className="text-xs text-foreground/45">
          Free hosting puts idle servers to sleep. Keep the schedule running with the included GitHub
          Actions workflow (see README → Auto crawl).
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold">Admin access</h2>
        <p className="text-xs text-foreground/55">
          {user?.is_admin ? (
            <>Signed in as <strong>{user.email}</strong> with admin access. The API key below is optional.</>
          ) : user ? (
            <>
              Signed in as {user.email}, which is not an admin account. Admin sign-in uses an address listed in{" "}
              <code>ADMIN_EMAILS</code> on the server together with Google sign-in; otherwise use the API key below.
            </>
          ) : (
            <>
              <Link href="/signin?next=/admin" className="underline underline-offset-4">
                Sign in
              </Link>{" "}
              with an admin account, or use the API key. The key is stored as <code>{ADMIN_KEY_STORAGE}</code> and
              sent as <code>X-Admin-Key</code> on protected routes.
            </>
          )}
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="password"
            value={adminKey}
            onChange={(e) => setAdminKey(e.target.value)}
            placeholder="Backend ADMIN_API_KEY"
            className={cn(fieldClass, "min-w-0 flex-1")}
            autoComplete="off"
          />
          <button
            type="button"
            onClick={saveAdminKey}
            className="border border-foreground px-4 py-2 text-sm hover:bg-foreground hover:text-background"
          >
            Save key
          </button>
        </div>
      </section>

      <section>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-widest text-foreground/45">
          Live statistics
        </h2>
        <dl className="grid grid-cols-2 border-y border-foreground/20 sm:grid-cols-3 lg:grid-cols-6">
          {figures.map((item) => (
            <div key={item.label} className="border-b border-foreground/10 px-3 py-3 lg:border-b-0">
              <dt className="text-xs uppercase tracking-wide text-foreground/50">{item.label}</dt>
              <dd className="mt-1 font-serif text-2xl tabular-nums">{item.value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="space-y-4 border border-border bg-surface p-5">
        <div>
          <h2 className="font-semibold">Story corrections</h2>
          <p className="mt-1 text-xs text-foreground/55">Corrections are recorded for review. Use IDs from story links and article details.</p>
        </div>
        <input
          value={correctionNote}
          onChange={(e) => setCorrectionNote(e.target.value)}
          placeholder="Correction note (optional)"
          className={fieldClass}
        />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <form className="space-y-2 border border-border p-3" onSubmit={(e) => {
            e.preventDefault();
            void handleCorrection(
              () => mergeStories(Number(mergeSourceId), Number(mergeTargetId), correctionNote, adminKey),
              "Stories merged and correction recorded.",
            );
          }}>
            <h3 className="text-sm font-semibold">Merge stories</h3>
            <input required type="number" min="1" value={mergeSourceId} onChange={(e) => setMergeSourceId(e.target.value)} placeholder="Story ID to move" className={fieldClass} />
            <input required type="number" min="1" value={mergeTargetId} onChange={(e) => setMergeTargetId(e.target.value)} placeholder="Target story ID" className={fieldClass} />
            <button className="border border-foreground px-3 py-1.5 text-xs font-semibold">Merge</button>
          </form>

          <form className="space-y-2 border border-border p-3" onSubmit={(e) => {
            e.preventDefault();
            const ids = splitArticleIds.split(",").map((id) => Number(id.trim())).filter((id) => Number.isInteger(id) && id > 0);
            void handleCorrection(
              () => splitStory(Number(splitStoryId), ids, correctionNote, adminKey),
              "Articles split into a new story.",
            );
          }}>
            <h3 className="text-sm font-semibold">Split articles</h3>
            <input required type="number" min="1" value={splitStoryId} onChange={(e) => setSplitStoryId(e.target.value)} placeholder="Current story ID" className={fieldClass} />
            <input required value={splitArticleIds} onChange={(e) => setSplitArticleIds(e.target.value)} placeholder="Article IDs, comma separated" className={fieldClass} />
            <button className="border border-foreground px-3 py-1.5 text-xs font-semibold">Split out</button>
          </form>

          <form className="space-y-2 border border-border p-3" onSubmit={(e) => {
            e.preventDefault();
            void handleCorrection(
              () => moveArticle(Number(moveArticleId), Number(moveTargetId), correctionNote, adminKey),
              "Article moved and correction recorded.",
            );
          }}>
            <h3 className="text-sm font-semibold">Move an article</h3>
            <input required type="number" min="1" value={moveArticleId} onChange={(e) => setMoveArticleId(e.target.value)} placeholder="Article ID" className={fieldClass} />
            <input required type="number" min="1" value={moveTargetId} onChange={(e) => setMoveTargetId(e.target.value)} placeholder="Target story ID" className={fieldClass} />
            <button className="border border-foreground px-3 py-1.5 text-xs font-semibold">Move article</button>
          </form>

          <form className="space-y-2 border border-border p-3" onSubmit={(e) => {
            e.preventDefault();
            if (!correctHeadline.trim() && !correctSummary.trim()) {
              toast("error", "Enter a corrected title or summary.");
              return;
            }
            void handleCorrection(
              () => correctStoryMetadata(Number(correctStoryId), {
                ...(correctHeadline.trim() ? { ai_headline: correctHeadline.trim() } : {}),
                ...(correctSummary.trim() ? { ai_summary: correctSummary.trim() } : {}),
                note: correctionNote,
              }, adminKey),
              "Story metadata corrected.",
            );
          }}>
            <h3 className="text-sm font-semibold">Correct story title or summary</h3>
            <input required type="number" min="1" value={correctStoryId} onChange={(e) => setCorrectStoryId(e.target.value)} placeholder="Story ID" className={fieldClass} />
            <input value={correctHeadline} onChange={(e) => setCorrectHeadline(e.target.value)} placeholder="Corrected title" className={fieldClass} />
            <textarea value={correctSummary} onChange={(e) => setCorrectSummary(e.target.value)} placeholder="Evidence-based summary" rows={2} className={fieldClass} />
            <button className="border border-foreground px-3 py-1.5 text-xs font-semibold">Save metadata</button>
          </form>

          <form className="space-y-2 border border-border p-3" onSubmit={(e) => {
            e.preventDefault();
            void handleCorrection(
              () => correctArticleStance(Number(correctArticleId), correctStance, correctionEvidence, correctionNote, adminKey),
              "Article stance corrected and saved as reviewed feedback.",
            );
          }}>
            <h3 className="text-sm font-semibold">Correct article stance</h3>
            <input required type="number" min="1" value={correctArticleId} onChange={(e) => setCorrectArticleId(e.target.value)} placeholder="Article ID" className={fieldClass} />
            <select value={correctStance} onChange={(e) => setCorrectStance(e.target.value as typeof correctStance)} className={fieldClass}>
              <option value="government_critical">Critical</option>
              <option value="government_neutral">Neutral</option>
              <option value="government_supportive">Supportive</option>
            </select>
            <textarea required value={correctionEvidence} onChange={(e) => setCorrectionEvidence(e.target.value)} placeholder="Evidence for this correction" rows={2} className={fieldClass} />
            <button className="border border-foreground px-3 py-1.5 text-xs font-semibold">Save stance</button>
          </form>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[280px_1fr]">
        <div className="h-fit border border-border bg-surface p-5">
          <h2 className="mb-4 font-semibold">Add portal</h2>
          <form onSubmit={handleAddSource} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-foreground/50">
                Name *
              </label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className={fieldClass}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-foreground/50">
                Domain *
              </label>
              <input
                required
                value={domain}
                onChange={(e) => setDomain(e.target.value)}
                placeholder="onlinekhabar.com"
                className={fieldClass}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-foreground/50">
                RSS URL
              </label>
              <input
                type="url"
                value={rss}
                onChange={(e) => setRss(e.target.value)}
                className={fieldClass}
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-foreground/50">
                Language
              </label>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className={fieldClass}
              >
                <option value="en">English</option>
                <option value="ne">Nepali</option>
                <option value="hi">Hindi</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={formLoading}
              className="w-full border border-foreground bg-foreground py-2.5 text-sm text-background disabled:opacity-50"
            >
              {formLoading ? "Saving…" : "Save portal"}
            </button>
          </form>
        </div>

        <div className="overflow-hidden border border-border bg-surface">
          <div className="flex items-center justify-between border-b border-border px-5 py-4">
            <h2 className="font-semibold">Portals ({sources.length})</h2>
            <button type="button" onClick={refreshData} className="text-sm text-foreground/60 underline underline-offset-2 hover:text-foreground">
              Refresh
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="border-b border-foreground/15 text-xs uppercase tracking-wide text-foreground/45">
                <tr>
                  <th className="px-5 py-3 font-medium">Portal</th>
                  <th className="px-3 py-3 font-medium">Lang</th>
                  <th className="px-3 py-3 font-medium">Type</th>
                  <th className="px-3 py-3 font-medium">Status</th>
                  <th className="px-3 py-3 font-medium"> </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {sources.map((s) => (
                  <tr key={s.id} className="hover:bg-background">
                    <td className="px-5 py-3">
                      <div className="font-semibold">{s.name}</div>
                      <a
                        href={`https://${s.domain}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-xs text-foreground/50 underline decoration-foreground/20 underline-offset-2 hover:text-foreground"
                      >
                        {s.domain}
                      </a>
                    </td>
                    <td className="px-3 py-3 text-xs font-semibold uppercase">{s.language}</td>
                    <td className="px-3 py-3 text-xs text-foreground/70">
                      {s.rss_url ? "RSS" : "Scrape"}
                    </td>
                    <td className="px-3 py-3">
                      <button
                        type="button"
                        onClick={() => toggleActive(s)}
                        className={cn(
                          "text-xs underline underline-offset-2",
                          s.is_active ? "text-foreground" : "text-foreground/45",
                        )}
                      >
                        {s.is_active ? "Active" : "Inactive"}
                      </button>
                    </td>
                    <td className="px-3 py-3">
                      <button
                        type="button"
                        onClick={() => handleDelete(s.id, s.name)}
                        disabled={deletingId === s.id}
                        className="text-xs text-accent underline underline-offset-2 disabled:opacity-50"
                      >
                        {deletingId === s.id ? "Removing…" : "Delete"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <section className="overflow-hidden border border-border bg-surface">
        <div className="border-b border-border px-5 py-4">
          <h2 className="font-semibold">Recent crawl runs</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="border-b border-foreground/15 text-xs uppercase tracking-wide text-foreground/45">
              <tr>
                <th className="px-5 py-3 font-medium">Started</th>
                <th className="px-3 py-3 font-medium">Status</th>
                <th className="px-3 py-3 font-medium">New articles</th>
                <th className="px-3 py-3 font-medium">Feeds OK / fail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {crawlRuns.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-5 py-8 text-center text-foreground/50">
                    No crawl runs recorded.
                  </td>
                </tr>
              ) : (
                crawlRuns.map((r) => (
                  <tr key={r.id}>
                    <td className="px-5 py-3 text-xs">
                      {r.started_at ? formatTimeAgo(r.started_at) : "—"}
                    </td>
                    <td className="px-3 py-3 font-semibold">{r.status ?? "—"}</td>
                    <td className="px-3 py-3 tabular-nums">{r.articles_new ?? 0}</td>
                    <td className="px-3 py-3 text-xs tabular-nums">
                      {r.feeds_succeeded ?? 0} / {r.feeds_failed ?? 0} failed
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <p className="flex flex-wrap items-baseline gap-3 border-t border-foreground/15 pt-4 text-sm">
        <span className="font-semibold">API</span>
        <a
          href={`${API_BASE}/docs`}
          target="_blank"
          rel="noreferrer"
          className="underline decoration-foreground/30 underline-offset-2 hover:decoration-foreground"
        >
          OpenAPI docs
        </a>
      </p>
    </div>
  );
}
