"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Bookmark, Trash2 } from "lucide-react";
import { StoryCard } from "@/components/StoryCard";
import { readSavedStories, SAVED_STORIES_EVENT, writeSavedStories } from "@/lib/saved-stories";
import type { StoryCardData } from "@/components/StoryCard";

export function SavedStories() {
  const [stories, setStories] = useState<StoryCardData[]>([]);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const sync = () => setStories(readSavedStories());
    sync();
    setReady(true);
    window.addEventListener(SAVED_STORIES_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(SAVED_STORIES_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  function clearSaved() {
    writeSavedStories([]);
    setStories([]);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foreground/20 pb-5">
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-accent">Your reading list</p>
          <h1 className="font-serif text-3xl font-semibold sm:text-4xl">Saved stories</h1>
          <p className="max-w-xl text-sm leading-relaxed text-foreground/65">
            Keep stories here to come back to them later. Your list stays in this browser on this device.
          </p>
        </div>
        {ready && stories.length > 0 && (
          <button
            type="button"
            onClick={clearSaved}
            className="inline-flex items-center gap-2 border border-border px-3 py-2 text-sm text-foreground/65 transition-colors hover:border-accent hover:text-accent"
          >
            <Trash2 size={15} aria-hidden="true" /> Clear list
          </button>
        )}
      </header>

      {!ready ? (
        <p className="py-12 text-sm text-foreground/55" aria-live="polite">Loading your saved stories…</p>
      ) : stories.length ? (
        <div className="divide-y divide-border">
          {stories.map((story) => <StoryCard key={story.id} story={story} />)}
        </div>
      ) : (
        <section className="border border-dashed border-foreground/20 bg-surface/60 px-6 py-12 text-center">
          <Bookmark size={24} className="mx-auto text-accent/80" aria-hidden="true" />
          <h2 className="mt-4 font-serif text-xl font-semibold">Nothing saved yet</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-foreground/60">
            Use the Save button on any story to add it to your reading list.
          </p>
          <Link href="/" className="mt-5 inline-flex border border-foreground bg-foreground px-4 py-2 text-sm text-background hover:bg-foreground/85">
            Browse the feed
          </Link>
        </section>
      )}
    </div>
  );
}
