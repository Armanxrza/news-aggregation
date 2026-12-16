import type { StoryCardData } from "@/components/StoryCard";

export const SAVED_STORIES_KEY = "sajhanews_saved_stories";
export const SAVED_STORIES_EVENT = "sajhanews:saved-stories-changed";

export function readSavedStories(): StoryCardData[] {
  if (typeof window === "undefined") return [];
  try {
    const value: unknown = JSON.parse(localStorage.getItem(SAVED_STORIES_KEY) || "[]");
    if (!Array.isArray(value)) return [];
    return value.filter(
      (story): story is StoryCardData =>
        typeof story === "object" &&
        story !== null &&
        Number.isInteger((story as StoryCardData).id) &&
        typeof (story as StoryCardData).ai_headline === "string",
    );
  } catch {
    return [];
  }
}

export function writeSavedStories(stories: StoryCardData[]): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(SAVED_STORIES_KEY, JSON.stringify(stories));
  window.dispatchEvent(new Event(SAVED_STORIES_EVENT));
}
