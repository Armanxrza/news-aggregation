/**
 * Typed API client for the SajhaNews backend.
 */

const rawApiBase = typeof window === "undefined"
  ? (process.env.BACKEND_INTERNAL_URL || process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000").trim()
  : (process.env.NEXT_PUBLIC_API_BASE || window.location.origin).trim();
export const API_BASE = (
  rawApiBase.startsWith("http://") || rawApiBase.startsWith("https://") || rawApiBase.startsWith("/")
    ? rawApiBase
    : `https://${rawApiBase}`
).replace(/\/+$/, "");

export const ADMIN_KEY_STORAGE = "sajhanews_admin_key";
export const AUTH_TOKEN_STORAGE = "sajhanews_auth_token";

/** A story is only listed publicly once this many independent outlets cover it. */
export const MIN_PUBLIC_SOURCES = 3;

// ---------------------------------------------------------------------------
// DTOs
// ---------------------------------------------------------------------------

export type FramingCounts = {
  government_critical: number;
  government_neutral: number;
  government_supportive: number;
  insufficient_evidence: number;
  analysis_unavailable: number;
  unclassified: number;
};

export interface StoryDTO {
  id: number;
  ai_headline: string;
  ai_summary: string | null;
  topic: string | null;
  bias_left_pct: number | null;
  bias_center_pct: number | null;
  bias_right_pct: number | null;
  bias_axis?: "government_pov" | string;
  gov_counts?: { critical: number; neutral: number; supportive: number };
  source_bias?: {
    source: string;
    pov: string;
    scores?: { critical: number; neutral: number; supportive: number };
  }[];
  created_at: string;
  source_count: number;
  article_count: number;
  thumbnail_url: string | null;
  sources: string[];
  languages: string[];
  framing_counts: FramingCounts;
  cluster_method: string | null;
  cluster_confidence: number | null;
  cluster_relationship?: string | null;
  cluster_evidence?: {
    relationship?: string;
    evidence?: string[];
    signals?: Record<string, unknown>;
  };
  event_identity?: {
    action: string | null;
    actors: string[];
    locations: string[];
    objects: string[];
    time_markers: string[];
  };
  related_story_ids?: number[];
  related_stories?: { id: number; ai_headline: string; topic: string | null }[];
  source_diversity?: { independent_sources: number; syndicated_articles: number };
  importance_score?: number;
  coverage_sufficient?: boolean;
  omitted_unrelated?: number;
  bias_note?: string | null;
}

export interface HeadlineComparisonRow {
  source: string;
  language: string | null;
  headline: string;
  framing: string | null;
  bias?: string | null;
  url: string;
}

export interface ClaimDTO {
  id: number;
  article_id: number | null;
  story_id: number | null;
  claim_text: string;
  status: "supported" | "contradicted" | "disputed" | "unverified";
  confidence: number | null;
  evidence: Record<string, unknown>;
  model: string | null;
  created_at: string | null;
}

export interface CoverageGapOutlet {
  id: number;
  name: string;
  domain: string;
  language: string | null;
}

export interface StoryDetailDTO extends StoryDTO {
  articles: ArticleDTO[];
  headline_comparison: HeadlineComparisonRow[];
  claims: ClaimDTO[];
  coverage_gap: CoverageGapOutlet[];
  methodology_note: string;
  timeline: {
    headline: string;
    source: string;
    url: string;
    published_at: string | null;
    is_syndicated_duplicate: boolean;
  }[];
}

export interface ArticleDTO {
  id: number;
  source_name: string;
  source_domain: string;
  source_language: string;
  source_bias: null;
  perspective_label: string | null;
  original_headline: string;
  url: string;
  thumbnail_url: string | null;
  published_at: string | null;
  snippet: string | null;
  political_bias: "left" | "center" | "right" | null;
  bias_confidence: number | null;
  bias_evidence: string | null;
  bias_model: string | null;
  government_framing: string | null;
  framing_confidence: number | null;
  framing_model: string | null;
  framing_evidence: string | null;
  framing_method: string | null;
  framing_scores?: Record<string, number> | null;
  entities: (string | { name?: string; type?: string; [key: string]: unknown })[];
  topics: string[];
  signals: Record<string, unknown>;
  editorial_context?: {
    version?: string;
    emotions?: {
      emotion: string;
      speaker: string;
      target: string | null;
      evidence: string;
      attributed: boolean;
      confidence: string;
    }[];
    overall_tone?: string;
    sensationalism_signal?: "possible" | "not_detected";
    sensational_words?: string[];
    method?: string;
    notice?: string;
  };
  duplicate_kind?: string | null;
  is_syndicated_duplicate?: boolean;
  analysis_status?: string | null;
}

export interface SourceDTO {
  id: number;
  name: string;
  domain: string;
  rss_url: string | null;
  default_bias: number | null;
  language: string | null;
  is_active: boolean;
  category: string | null;
  ownership_notes: string | null;
  transparency_notes: string | null;
  perspective_label: string;
  perspective_confidence: number | null;
  perspective_evidence: string | null;
  last_crawl_at: string | null;
  last_crawl_status: string | null;
  last_error: string | null;
  article_count: number;
  framing_history: Record<string, number> | null;
}

export interface SourceDetailDTO extends SourceDTO {
  recent_articles: ArticleDTO[];
}

export interface StatsDTO {
  total_stories: number;
  total_articles: number;
  total_sources: number;
  active_sources: number;
  nepali_sources: number;
  claims: number;
  crawl_runs: number;
}

export interface TopicDTO {
  topic: string;
  count: number;
}

export interface CoverageDistributionDTO {
  total_articles: number;
  classified_articles: number;
  today_articles: number;
  latest_published_at: string | null;
  counts: FramingCounts & {
    insufficient_evidence?: number;
    analysis_unavailable?: number;
  };
  bias_counts?: { left: number; center: number; right: number };
}

export interface StoriesPageDTO {
  items: StoryDTO[];
  total: number;
  skip: number;
  limit: number;
  has_more: boolean;
}

export interface SearchResultDTO {
  query: string;
  stories: StoryDTO[];
  articles: ArticleDTO[];
}

export interface AnalyticsOverviewDTO {
  articles_by_language: Record<string, number>;
  articles_by_topic: Record<string, number>;
  framing: FramingCounts;
  claims_by_status: Record<string, number>;
  sources_active: number;
  sources_total: number;
  last_crawl: {
    id: number;
    started_at: string | null;
    status: string | null;
    articles_new: number | null;
    feeds_failed: number | null;
  } | null;
}

export interface CrawlRunDTO {
  id: number;
  started_at: string | null;
  finished_at: string | null;
  status: string | null;
  feeds_attempted: number | null;
  feeds_succeeded: number | null;
  feeds_failed: number | null;
  articles_new: number | null;
  errors: unknown[];
}

export interface FetchStoriesParams {
  topic?: string;
  lang?: string;
  search?: string;
  skip?: number;
  limit?: number;
  min_sources?: number;
}

export interface SourceCreatePayload {
  name: string;
  domain: string;
  rss_url?: string | null;
  language?: string;
  category?: string;
  ownership_notes?: string | null;
  perspective_label?: string;
}

export interface SourceUpdatePayload {
  name?: string;
  rss_url?: string | null;
  language?: string;
  is_active?: boolean;
  category?: string;
  ownership_notes?: string | null;
  perspective_label?: string | null;
}

// ---------------------------------------------------------------------------
// Fetch helpers
// ---------------------------------------------------------------------------

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  const res = await fetch(url, {
    ...init,
    cache: init?.cache ?? "no-store",
    signal: AbortSignal.timeout(20000),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    let message = `Request failed: ${res.status}`;
    if (typeof err.detail === "string") message = err.detail;
    else if (Array.isArray(err.detail) && typeof err.detail[0]?.msg === "string") {
      message = err.detail[0].msg;
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export function getStoredAuthToken(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem(AUTH_TOKEN_STORAGE) || "";
}

/**
 * Client-side admin requests. Sends the shared X-Admin-Key when one is saved
 * and the signed-in session token, so either an admin key or an admin account works.
 */
export async function adminFetch<T>(
  path: string,
  init: RequestInit = {},
  adminKey?: string | null,
): Promise<T> {
  const key =
    adminKey ??
    (typeof window !== "undefined"
      ? localStorage.getItem(ADMIN_KEY_STORAGE)
      : null);
  const token = getStoredAuthToken();
  const headers = new Headers(init.headers);
  if (key) headers.set("X-Admin-Key", key);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return apiFetch<T>(path, { ...init, headers });
}

// ---------------------------------------------------------------------------
// Sign-in
// ---------------------------------------------------------------------------

export interface AuthUser {
  id: number;
  email: string;
  name: string;
  avatar_url: string | null;
  is_admin: boolean;
  has_password: boolean;
  has_google: boolean;
}

export interface AuthSession {
  token: string;
  user: AuthUser;
}

export interface AuthConfig {
  google_client_id: string | null;
  registration_open: boolean;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return apiFetch<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fetchAuthConfig(): Promise<AuthConfig> {
  return apiFetch<AuthConfig>("/api/auth/config");
}

export function registerAccount(email: string, password: string, name: string): Promise<AuthSession> {
  return postJson<AuthSession>("/api/auth/register", { email, password, name });
}

export function loginWithPassword(email: string, password: string): Promise<AuthSession> {
  return postJson<AuthSession>("/api/auth/login", { email, password });
}

export function loginWithGoogle(credential: string): Promise<AuthSession> {
  return postJson<AuthSession>("/api/auth/google", { credential });
}

export function fetchCurrentUser(token: string): Promise<{ user: AuthUser }> {
  return apiFetch<{ user: AuthUser }>("/api/auth/me", {
    headers: { Authorization: `Bearer ${token}` },
  });
}

export function getStoredAdminKey(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem(ADMIN_KEY_STORAGE) || "";
}

export function setStoredAdminKey(key: string): void {
  if (typeof window === "undefined") return;
  if (key.trim()) localStorage.setItem(ADMIN_KEY_STORAGE, key.trim());
  else localStorage.removeItem(ADMIN_KEY_STORAGE);
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

export async function fetchHealth(): Promise<{ status: string }> {
  return apiFetch("/api/health");
}

export async function fetchStories(
  params?: FetchStoriesParams,
): Promise<StoriesPageDTO> {
  const url = new URL(`${API_BASE}/api/stories`);
  if (params?.topic && params.topic.toLowerCase() !== "all") {
    url.searchParams.set("topic", params.topic);
  }
  if (params?.lang && params.lang.toLowerCase() !== "all") {
    url.searchParams.set("lang", params.lang);
  }
  if (params?.search?.trim()) {
    url.searchParams.set("search", params.search.trim());
  }
  if (typeof params?.skip === "number") {
    url.searchParams.set("skip", String(params.skip));
  }
  if (typeof params?.limit === "number") {
    url.searchParams.set("limit", String(params.limit));
  }
  if (typeof params?.min_sources === "number") {
    url.searchParams.set("min_sources", String(params.min_sources));
  }
  return apiFetch(url.pathname + url.search);
}

export async function fetchTopics(): Promise<TopicDTO[]> {
  try {
    return await apiFetch("/api/topics");
  } catch {
    return [];
  }
}

export async function fetchCoverageDistribution(): Promise<CoverageDistributionDTO> {
  return apiFetch("/api/coverage-distribution");
}

export async function fetchStoryDetail(id: number): Promise<StoryDetailDTO> {
  return apiFetch(`/api/stories/${id}`);
}

export async function fetchSources(): Promise<SourceDTO[]> {
  return apiFetch("/api/sources");
}

export async function fetchSourceDetail(id: number): Promise<SourceDetailDTO> {
  return apiFetch(`/api/sources/${id}`);
}

export async function fetchStats(): Promise<StatsDTO> {
  return apiFetch("/api/stats");
}

export async function fetchSearch(
  q: string,
  lang?: string,
): Promise<SearchResultDTO> {
  const url = new URL(`${API_BASE}/api/search`);
  url.searchParams.set("q", q);
  url.searchParams.set("min_sources", String(MIN_PUBLIC_SOURCES));
  if (lang && lang.toLowerCase() !== "all") {
    url.searchParams.set("lang", lang);
  }
  return apiFetch(url.pathname + url.search);
}

export async function fetchAnalyticsOverview(): Promise<AnalyticsOverviewDTO> {
  return apiFetch("/api/analytics/overview");
}

export async function fetchClaims(params?: {
  status?: string;
  story_id?: number;
}): Promise<ClaimDTO[]> {
  const url = new URL(`${API_BASE}/api/claims`);
  if (params?.status) url.searchParams.set("status", params.status);
  if (params?.story_id) url.searchParams.set("story_id", String(params.story_id));
  return apiFetch(url.pathname + url.search);
}

export async function fetchCrawlRuns(limit = 20): Promise<CrawlRunDTO[]> {
  return apiFetch(`/api/crawl-runs?limit=${limit}`);
}

export async function triggerCrawl(
  adminKey?: string | null,
): Promise<{ message: string; started?: boolean }> {
  if (typeof window !== "undefined") {
    return adminFetch("/api/crawl", { method: "POST" }, adminKey);
  }
  const key = process.env.ADMIN_API_KEY;
  const headers: HeadersInit = {};
  if (key) headers["X-Admin-Key"] = key;
  return apiFetch("/api/crawl", { method: "POST", headers });
}

export interface AutoCrawlStatus {
  enabled: boolean;
  interval_minutes: number;
  min_interval_minutes: number;
  last_run_at: string | null;
  next_run_at: string | null;
  running: boolean;
  job: string | null;
  last_crawl: {
    started_at: string | null;
    status: string | null;
    articles_new: number | null;
  } | null;
}

export async function fetchAutoCrawl(adminKey?: string | null): Promise<AutoCrawlStatus> {
  return adminFetch("/api/auto-crawl", {}, adminKey);
}

export async function updateAutoCrawl(
  payload: { enabled?: boolean; interval_minutes?: number },
  adminKey?: string | null,
): Promise<AutoCrawlStatus> {
  return adminFetch(
    "/api/auto-crawl",
    { method: "PUT", body: JSON.stringify(payload) },
    adminKey,
  );
}

export async function triggerRecluster(adminKey?: string | null): Promise<{ message: string }> {
  return adminFetch("/api/recluster", { method: "POST" }, adminKey);
}

export async function createSource(
  payload: SourceCreatePayload,
  adminKey?: string | null,
): Promise<SourceDTO> {
  return adminFetch(
    "/api/sources",
    { method: "POST", body: JSON.stringify(payload) },
    adminKey,
  );
}

export async function updateSource(
  id: number,
  payload: SourceUpdatePayload,
  adminKey?: string | null,
): Promise<SourceDTO> {
  return adminFetch(
    `/api/sources/${id}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    adminKey,
  );
}

export async function deleteSource(
  id: number,
  adminKey?: string | null,
): Promise<void> {
  await adminFetch(`/api/sources/${id}`, { method: "DELETE" }, adminKey);
}

export async function analyzeStoryClaims(
  storyId: number,
  adminKey?: string | null,
): Promise<{ processed_articles: number; claims: ClaimDTO[] }> {
  return adminFetch(
    `/api/stories/${storyId}/analyze-claims`,
    { method: "POST" },
    adminKey,
  );
}

export async function analyzeArticleFraming(
  articleId: number,
  adminKey?: string | null,
): Promise<ArticleDTO> {
  return adminFetch(
    `/api/articles/${articleId}/analyze-framing`,
    { method: "POST" },
    adminKey,
  );
}

export interface FramingPreview {
  found: boolean;
  message: string;
  story_id: number | null;
  headline: string | null;
  sources: string[];
  source_count: number;
  coverage_sufficient: boolean;
  omitted_unrelated: number;
  label: string | null;
  scores: { critical: number; neutral: number; supportive: number } | null;
}

export interface FramingModelInfo {
  model: string;
  task: string;
  nepal_finetuned: boolean;
  metrics: {
    holdout_accuracy?: number;
    holdout_macro_f1?: number;
    rows?: number;
    note?: string;
    per_label_f1?: Record<string, number>;
  } | null;
}

export async function fetchFramingModel(): Promise<FramingModelInfo> {
  return apiFetch<FramingModelInfo>("/api/framing/model");
}

export async function previewFraming(text: string): Promise<FramingPreview> {
  return apiFetch<FramingPreview>("/api/framing/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

export async function mergeStories(
  source_story_id: number,
  target_story_id: number,
  note: string,
  adminKey?: string | null,
): Promise<{ moved_articles: number; target_story_id: number }> {
  return adminFetch("/api/stories/merge", {
    method: "POST",
    body: JSON.stringify({ source_story_id, target_story_id, note }),
  }, adminKey);
}

export async function splitStory(
  story_id: number,
  article_ids: number[],
  note: string,
  adminKey?: string | null,
): Promise<{ new_story_id: number; article_ids: number[] }> {
  return adminFetch("/api/stories/split", {
    method: "POST",
    body: JSON.stringify({ story_id, article_ids, note }),
  }, adminKey);
}

export async function moveArticle(
  article_id: number,
  target_story_id: number,
  note: string,
  adminKey?: string | null,
): Promise<{ article_id: number; source_story_id: number | null; target_story_id: number }> {
  return adminFetch(`/api/articles/${article_id}/move`, {
    method: "POST",
    body: JSON.stringify({ target_story_id, note }),
  }, adminKey);
}

export async function correctStoryMetadata(
  story_id: number,
  payload: { ai_headline?: string; ai_summary?: string; topic?: string; note?: string },
  adminKey?: string | null,
): Promise<StoryDTO> {
  return adminFetch(`/api/stories/${story_id}/correction`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  }, adminKey);
}

export async function correctArticleStance(
  article_id: number,
  label: "government_critical" | "government_neutral" | "government_supportive",
  evidence: string,
  note: string,
  adminKey?: string | null,
): Promise<ArticleDTO> {
  return adminFetch(`/api/articles/${article_id}/stance-correction`, {
    method: "POST",
    body: JSON.stringify({ label, evidence, note }),
  }, adminKey);
}

export async function resetDatabase(
  adminKey?: string | null,
): Promise<{ ok: boolean; message: string; sources_seeded: number; demo_articles: number }> {
  return adminFetch(
    "/api/admin/reset-db",
    { method: "POST" },
    adminKey,
  );
}

