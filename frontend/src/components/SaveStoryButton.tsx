"use client";

import { useEffect, useState } from "react";
import { Bookmark, BookmarkCheck } from "lucide-react";
import type { StoryCardData } from "@/components/StoryCard";
import { readSavedStories, SAVED_STORIES_EVENT, writeSavedStories } from "@/lib/saved-stories";

export function SaveStoryButton({ story }: { story: StoryCardData }) {
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const sync = () => setSaved(readSavedStories().some((item) => item.id === story.id));
    sync();
    window.addEventListener(SAVED_STORIES_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(SAVED_STORIES_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, [story.id]);

  function toggleSaved() {
    const current = readSavedStories();
    const next = saved
      ? current.filter((item) => item.id !== story.id)
      : [story, ...current.filter((item) => item.id !== story.id)];
    writeSavedStories(next);
    setSaved(!saved);
  }

  return (
    <button
      type="button"
      onClick={toggleSaved}
      aria-pressed={saved}
      aria-label={saved ? "Remove saved story" : "Save story"}
      title={saved ? "Remove from saved stories" : "Save for later"}
      className="absolute right-0 top-0 z-10 inline-flex h-9 items-center gap-1.5 border border-border bg-background/95 px-2.5 text-xs font-medium text-foreground/70 transition-colors hover:border-foreground/45 hover:text-foreground focus-visible:outline-offset-2"
    >
      {saved ? <BookmarkCheck size={15} aria-hidden="true" /> : <Bookmark size={15} aria-hidden="true" />}
      <span className="hidden sm:inline">{saved ? "Saved" : "Save"}</span>
    </button>
  );
}
