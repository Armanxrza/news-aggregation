import Link from "next/link";
import { StoryCard } from "@/components/StoryCard";
import { RefreshFeedButton } from "@/components/RefreshFeedButton";
import { fetchStories } from "@/lib/api";

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<{ topic?: string; lang?: string; search?: string; page?: string }>;
}) {
  const { topic, lang, search, page: pageParam } = (await searchParams) ?? {};
  const currentPage = Math.max(1, Number(pageParam) || 1);
  const pageSize = 12;
  const skip = (currentPage - 1) * pageSize;

  let fetchError = false;
  let pageData = {
    items: [] as Awaited<ReturnType<typeof fetchStories>>["items"],
    total: 0,
    has_more: false,
  };

  try {
    pageData = await fetchStories({
      topic,
      lang,
      search,
      skip,
      limit: pageSize,
      min_sources: 3,
    });
  } catch {
    fetchError = true;
  }

  const activeTopic = topic || "All";
  const topicLinks = ["All", "Nepal", "Politics", "Business", "Sports", "World"];
  const totalPages = Math.max(1, Math.ceil(pageData.total / pageSize));
  const [featured, ...rest] = pageData.items;

  function pageHref(page: number) {
    const params = new URLSearchParams();
    if (topic) params.set("topic", topic);
    if (lang) params.set("lang", lang);
    if (search) params.set("search", search);
    if (page > 1) params.set("page", String(page));
    const q = params.toString();
    return q ? `/?${q}` : "/";
  }

  return (
    <div className="space-y-7">
      <header className="grid gap-6 border-b border-foreground/25 pb-6 md:grid-cols-[minmax(0,1fr)_15rem] md:items-end">
        <div className="max-w-3xl space-y-3">
          <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-accent">
            <span className="h-px w-6 bg-accent" aria-hidden="true" /> Nepal &amp; the world, in context
          </p>
          <h1 className="font-serif text-4xl font-semibold leading-[1.04] tracking-tight sm:text-5xl">
            The news, <span className="text-accent">seen together.</span>
          </h1>
          <p className="max-w-2xl text-[15px] leading-relaxed text-foreground/70">
            Follow the stories multiple independent outlets are covering, then compare what each one emphasizes.
          </p>
        </div>
        <aside className="flex items-center gap-3 border-l-2 border-accent/70 bg-surface/70 px-4 py-3 md:mb-1">
          <span className="font-serif text-3xl font-semibold leading-none text-accent">3+</span>
          <p className="text-xs leading-relaxed text-foreground/65">
            independent outlets must cover an event before it enters this feed
          </p>
        </aside>
      </header>

      <div className="flex flex-wrap items-end gap-4 border-b border-foreground/15 pb-4">
        <form action="/" method="get" role="search" className="flex min-w-0 flex-1 gap-2 sm:max-w-md">
          {topic && <input type="hidden" name="topic" value={topic} />}
          {lang && <input type="hidden" name="lang" value={lang} />}
          <input
            name="search"
            defaultValue={search}
            placeholder="Search stories"
            aria-label="Search stories"
            className="min-w-0 flex-1 border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-foreground"
          />
          <button
            type="submit"
            className="shrink-0 border border-foreground bg-foreground px-3 py-2 text-sm text-background"
          >
            Search
          </button>
        </form>
        <div className="ml-auto">
          <RefreshFeedButton />
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
        <nav className="flex flex-wrap items-center gap-x-2 gap-y-2 text-sm" aria-label="Filter by topic">
          {topicLinks.map((item) => {
            const params = new URLSearchParams();
            if (item !== "All") params.set("topic", item);
            if (lang) params.set("lang", lang);
            if (search) params.set("search", search);
            const href = params.toString() ? `/?${params}` : "/";
            const active = activeTopic.toLowerCase() === item.toLowerCase();
            return (
              <Link
                key={item}
                href={href}
                className={`border px-3 py-1.5 transition-colors ${
                  active
                    ? "border-foreground bg-foreground text-background"
                    : "border-transparent text-foreground/60 hover:border-border hover:text-foreground"
                }`}
                aria-current={active ? "page" : undefined}
              >
                {item}
              </Link>
            );
          })}
        </nav>
        <nav className="flex items-center gap-1 text-xs" aria-label="Filter by language">
          <span className="mr-2 hidden uppercase tracking-[0.14em] text-foreground/40 sm:inline">Language</span>
          {[
            ["All", ""],
            ["नेपाली", "ne"],
            ["EN", "en"],
          ].map(([label, value]) => {
            const params = new URLSearchParams();
            if (topic) params.set("topic", topic);
            if (search) params.set("search", search);
            if (value) params.set("lang", value);
            const href = params.toString() ? `/?${params}` : "/";
            const active = (lang || "") === value;
            return (
              <Link
                key={label}
                href={href}
                className={`px-2 py-1 underline-offset-4 ${
                  active
                    ? "font-semibold text-accent underline decoration-accent"
                    : "text-foreground/55 hover:text-foreground"
                }`}
                aria-current={active ? "page" : undefined}
              >
                {label}
              </Link>
            );
          })}
        </nav>
      </div>

      <section className="grid gap-px border border-border bg-border sm:grid-cols-3" aria-label="How to read SajhaNews">
        <div className="bg-surface/75 px-4 py-3">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-accent">Shared coverage</p>
          <p className="mt-1 text-xs leading-relaxed text-foreground/65">A story needs at least three independent sources.</p>
        </div>
        <div className="bg-surface/75 px-4 py-3">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-accent">Different angles</p>
          <p className="mt-1 text-xs leading-relaxed text-foreground/65">Open a story to compare the articles side by side.</p>
        </div>
        <div className="bg-surface/75 px-4 py-3">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-accent">Evidence first</p>
          <p className="mt-1 text-xs leading-relaxed text-foreground/65">Framing is shown only when there is enough coverage.</p>
        </div>
      </section>

      {fetchError ? (
        <section className="border border-accent/30 bg-surface px-5 py-8">
          <h2 className="font-serif text-xl font-semibold">The news feed is temporarily unavailable</h2>
          <p className="mt-2 text-sm text-foreground/65">
            Please try again shortly. If this continues, the SajhaNews service may be restarting.
          </p>
        </section>
      ) : pageData.items.length === 0 ? (
        <section className="border border-dashed border-foreground/20 bg-surface/60 px-6 py-12 text-center">
          <h2 className="font-serif text-xl font-semibold">
            {search ? "No stories match this search" : topic || lang ? "No stories in this view" : "Waiting for a shared story"}
          </h2>
          <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-foreground/60">
            {search || topic || lang
              ? "SajhaNews shows stories after at least three independent outlets cover the same event. Try another topic or clear your filters."
              : "Stories appear after at least three independent outlets cover the same event. There are no qualifying story clusters in the feed right now; check back after the next crawl."}
          </p>
          {(search || topic || lang) && (
            <Link href="/" className="mt-5 inline-flex border border-foreground bg-foreground px-4 py-2 text-sm text-background hover:bg-foreground/85">
              Clear filters
            </Link>
          )}
        </section>
      ) : (
        <div>
          {currentPage === 1 && featured && <StoryCard story={featured} featured />}
          <div>
            {(currentPage === 1 ? rest : pageData.items).map((story) => (
              <StoryCard key={story.id} story={story} />
            ))}
          </div>
        </div>
      )}

      {pageData.total > pageSize && (
        <nav className="flex items-center justify-center gap-4 pt-2 text-sm">
          {currentPage > 1 && (
            <Link
              href={pageHref(currentPage - 1)}
              className="underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground"
            >
              Previous
            </Link>
          )}
          <span className="text-xs text-foreground/50">
            {currentPage} / {totalPages}
          </span>
          {pageData.has_more && (
            <Link
              href={pageHref(currentPage + 1)}
              className="underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground"
            >
              Next
            </Link>
          )}
        </nav>
      )}
    </div>
  );
}
