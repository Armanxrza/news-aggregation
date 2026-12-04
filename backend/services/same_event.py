"""Same-event check for headlines.

Hash embeddings treat unrelated Devanagari headlines as near duplicates because
they share script-level character patterns. Coverage grouping uses this check
instead: two headlines are the same event only when their distinctive words
agree. A number that appears on both sides must overlap when both sides cite
figures. Cross-lingual paraphrases with no shared words are not guessed.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import log
from typing import Iterable

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# cluster_method prefixes written by services.clustering. Clusters decided on
# wording and names (or by an admin) are kept whole. Clusters decided on event
# frames are re-checked below, where lead text also counts as a link, so
# outlets that word one event differently stay together.
KEEP_WHOLE_CLUSTER_PREFIXES = ("lexical-event", "admin_")
LEAD_LINKED_CLUSTER_PREFIXES = ("event-frame", "new_story_event_frame")

_SUFFIXES = (
    "हरूको",
    "हरुको",
    "हरूमा",
    "हरुमा",
    "हरूले",
    "हरुले",
    "लाई",
    "बाट",
    "देखि",
    "सम्म",
    "माथि",
    "पछि",
    "हरू",
    "हरु",
    "को",
    "का",
    "की",
    "ले",
    "मा",
    "मै",
)

_STOP = {
    "about",
    "after",
    "also",
    "amid",
    "and",
    "are",
    "been",
    "before",
    "being",
    "but",
    "for",
    "from",
    "had",
    "has",
    "have",
    "her",
    "his",
    "into",
    "its",
    "more",
    "new",
    "not",
    "our",
    "out",
    "over",
    "said",
    "says",
    "than",
    "that",
    "the",
    "their",
    "there",
    "they",
    "this",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "will",
    "with",
    "within",
    "the",
    "र",
    "छ",
    "छन्",
    "गरे",
    "भने",
    "भएको",
    "तथा",
    "पनि",
    "एक",
    "यो",
    "त्यो",
    "लागि",
    "अनुसार",
    "बारे",
    "गर्ने",
    "हुने",
    "लाई",
    "मात्र",
    "आज",
    "भन्दा",
    "सम्म",
    "देखि",
    "नेपाल",
    "नेपालमा",
    "नेपालको",
    "सरकार",
    "सरकारले",
    "मा",
    "को",
    "का",
    "की",
    "ले",
}


def _stem(token: str) -> str:
    if token.isdigit():
        return token
    changed = True
    while changed and len(token) > 4:
        changed = False
        for suffix in _SUFFIXES:
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                token = token[: -len(suffix)]
                changed = True
                break
    if len(token) > 5 and token.endswith("s") and not token.endswith("ss"):
        token = token[:-1]
    return token


def stems(text: str) -> set[str]:
    """Distinctive stems. Digits are kept. Function words are dropped."""
    raw = (text or "").translate(_DEVANAGARI_DIGITS).casefold()
    found: set[str] = set()
    for token in re.findall(r"[0-9]+|[a-z]{3,}|[\u0900-\u097f]{2,}", raw):
        stem = _stem(token)
        if not stem or stem in _STOP:
            continue
        if stem.isdigit() or len(stem) >= 3:
            found.add(stem)
    return found


def event_score(left: str, right: str) -> float:
    """1 when the headlines are the same wording, else the share of the shorter stem set."""
    a = " ".join((left or "").split())
    b = " ".join((right or "").split())
    if a and a.casefold() == b.casefold() and len(a) > 8:
        return 1.0
    if not same_event(left, right):
        return 0.0
    ta, tb = stems(left), stems(right)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def same_event(left: str, right: str) -> bool:
    """True when two headlines are about the same reported event."""
    a = " ".join((left or "").split())
    b = " ".join((right or "").split())
    if not a or not b:
        return False
    if a.casefold() == b.casefold() and len(a) > 8:
        return True

    ta, tb = stems(a), stems(b)
    if not ta or not tb:
        return False
    shared = ta & tb
    numbers_a = {token for token in ta if token.isdigit()}
    numbers_b = {token for token in tb if token.isdigit()}
    content_shared = {token for token in shared if not token.isdigit()}
    if len(content_shared) < 2:
        return False
    if numbers_a and numbers_b and not (numbers_a & numbers_b) and len(content_shared) < 4:
        return False

    smaller = ta if len(ta) <= len(tb) else tb
    containment = len(shared) / len(smaller)
    jaccard = len(shared) / len(ta | tb)
    if containment >= 0.6:
        return True
    if jaccard >= 0.45:
        return True
    return len(content_shared) >= 4 and containment >= 0.45


def _component_map(
    headlines: list[str],
    docs: list[ArticleDoc] | None = None,
) -> dict[int, list[int]]:
    """Group headlines linked by `same_event`, or by lexical lead overlap when `docs` is given."""
    parent = list(range(len(headlines)))
    index_for_docs = LexicalIndex(docs) if docs else None

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(len(headlines)):
        for j in range(i + 1, len(headlines)):
            linked = same_event(headlines[i], headlines[j]) or bool(
                docs and index_for_docs and match_documents(docs[i], docs[j], index_for_docs)
            )
            if linked:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri

    groups: dict[int, list[int]] = {}
    for index in range(len(headlines)):
        groups.setdefault(find(index), []).append(index)
    return groups


def _matches(headline: str, preferred: str | None) -> bool:
    if not preferred:
        return False
    if headline.strip() == preferred.strip():
        return True
    return same_event(headline, preferred)


def focus_coverage(
    articles: list,
    preferred: str | None = None,
    cluster_method: str | None = None,
) -> tuple[list, dict]:
    """Keep the headlines that belong to one event.

    A lexical core of two or more headlines wins, and singletons that do not
    share that event are left out. A cluster with no lexical links is kept
    whole when it was seeded or matched on the title. Clusters whose only
    evidence is the hash embedding keep the headline that matches the story
    title, because that embedding matches script rather than the event.
    """
    headlines = [(getattr(article, "original_headline", None) or "") for article in articles]
    if not articles:
        return [], {
            "omitted": 0,
            "coverage_sufficient": False,
            "headline": preferred or "",
            "bias_note": "Not enough related coverage to show bias.",
            "source_count": 0,
        }

    method = cluster_method or ""
    if method.startswith(KEEP_WHOLE_CLUSTER_PREFIXES):
        # The clustering step already weighed names, places, dates and wording
        # for these stories. Outlets that frame one event differently use
        # different headlines, so re-filtering by headline words here would
        # discard exactly the coverage the feed exists to compare.
        return _summarize(articles, list(range(len(articles))), headlines, preferred)

    docs = None
    if method.startswith(LEAD_LINKED_CLUSTER_PREFIXES):
        docs = [
            make_doc(headline, getattr(article, "content_text", None))
            for headline, article in zip(headlines, articles)
        ]
    groups = list(_component_map(headlines, docs).values())
    largest = max(groups, key=lambda group: (len(group), -group[0]))
    if len(largest) >= 2:
        chosen = largest
        if preferred:
            for group in groups:
                if len(group) == len(largest) and any(
                    _matches(headlines[index], preferred) for index in group
                ):
                    chosen = group
                    break
    else:
        trusted = (cluster_method or "") not in {"embedding", "hybrid"}
        if trusted:
            chosen = list(range(len(articles)))
        else:
            chosen = [
                index
                for index, headline in enumerate(headlines)
                if _matches(headline, preferred)
            ]
            if not chosen:
                chosen = [0]

    return _summarize(articles, chosen, headlines, preferred)


def _summarize(
    articles: list,
    chosen: list[int],
    headlines: list[str],
    preferred: str | None,
) -> tuple[list, dict]:
    kept = [articles[index] for index in chosen]
    if preferred and any(_matches(headlines[index], preferred) for index in chosen):
        display = preferred
    else:
        display = min(
            (headlines[index] for index in chosen if headlines[index].strip()),
            key=len,
            default=preferred or "",
        )
    source_ids = {
        getattr(article, "source_id", None)
        for article in kept
        if getattr(article, "source_id", None) is not None
    }
    sufficient = len(source_ids) >= 2
    return kept, {
        "omitted": len(articles) - len(kept),
        "coverage_sufficient": sufficient,
        "headline": display,
        "bias_note": None if sufficient else "Not enough related coverage to show bias.",
        "source_count": len(source_ids),
    }


# ── Rarity-weighted lexical matching ───────────────────────────────────────────
# Different outlets word one event differently. Names, places, numbers and unusual
# terms count for more than words found in most headlines. Callers still apply the
# hard conflict checks (different location or year) before trusting a match.

LEAD_CHARS = 320
MAX_ARTICLES_PER_STORY = 8

# Minimum evidence for a body-text match when headlines are not already the
# same event by the stricter headline check.
MIN_SHARED_TERMS = 3
MIN_SHARED_TERMS_WITH_NUMBER = 2
MIN_SCORE = 0.34
MIN_SCORE_WITH_NUMBER = 0.28
STRONG_SHARED_TERMS = 6
STRONG_MIN_SCORE = 0.22
UNION_MIN_SHARED_TERMS = 4
UNION_MIN_SCORE = 0.45
UNION_MIN_HEAD_TERMS = 2
# Two stories are one event when a new report strongly matches both.
STORY_BRIDGE_SCORE = 0.4


@dataclass(frozen=True)
class ArticleDoc:
    headline: str
    head: frozenset[str]
    body: frozenset[str]


@dataclass(frozen=True)
class LexicalMatch:
    score: float
    shared_terms: tuple[str, ...]
    reason: str


@lru_cache(maxsize=16384)
def _make_doc(headline: str, lead: str) -> ArticleDoc:
    head = frozenset(stems(headline))
    body = frozenset(head | stems(lead))
    return ArticleDoc(headline=headline, head=head, body=body)


def make_doc(headline: str | None, lead: str | None) -> ArticleDoc:
    """Stem sets for one article. Cached because every crawl re-reads recent stories."""
    return _make_doc((headline or "").strip(), (lead or "")[:LEAD_CHARS])


def _is_number(token: str) -> bool:
    return token.isdigit() and len(token) >= 2


class LexicalIndex:
    """Document frequencies over the candidate pool, used to weight rare terms."""

    def __init__(self, docs: Iterable[ArticleDoc]):
        self.count = 0
        self.df: Counter[str] = Counter()
        for doc in docs:
            self.count += 1
            self.df.update(doc.body)

    def weight(self, token: str) -> float:
        if token.isdigit() and len(token) < 2:
            return 0.0
        return log((self.count + 1) / (self.df.get(token, 0) + 1)) + 1.0

    def total(self, tokens: Iterable[str]) -> float:
        return sum(self.weight(token) for token in tokens)


def match_documents(new: ArticleDoc, old: ArticleDoc, index: LexicalIndex) -> LexicalMatch | None:
    shared = new.body & old.body
    if not shared:
        return None
    shared_terms = sorted(shared)
    shared_words = [t for t in shared_terms if not t.isdigit()]
    shared_numbers = [t for t in shared_terms if _is_number(t)]
    denominator = min(index.total(new.body), index.total(old.body))
    score = index.total(shared) / denominator if denominator else 0.0

    # Two different figures in the headlines usually mean a different data point.
    new_numbers = {t for t in new.head if _is_number(t)}
    old_numbers = {t for t in old.head if _is_number(t)}
    number_conflict = bool(new_numbers and old_numbers and not (new_numbers & old_numbers))

    if same_event(new.headline, old.headline):
        return LexicalMatch(max(score, 0.6), tuple(shared_terms[:12]), "Headlines describe the same reported event.")

    head_overlap = [t for t in (new.head & old.head) if not t.isdigit()]
    if not head_overlap:
        return None
    required_words = MIN_SHARED_TERMS + (2 if number_conflict else 0)
    if len(shared_words) >= required_words and score >= MIN_SCORE:
        return LexicalMatch(score, tuple(shared_terms[:12]), "Headlines and lead text share distinctive terms.")
    # Long leads dilute the score, so many shared terms also count on their own.
    if (
        not number_conflict
        and len(shared_words) >= STRONG_SHARED_TERMS
        and score >= STRONG_MIN_SCORE
    ):
        return LexicalMatch(score, tuple(shared_terms[:12]), "Both reports share many distinctive terms.")
    if (
        not number_conflict
        and shared_numbers
        and len(shared_words) >= MIN_SHARED_TERMS_WITH_NUMBER
        and score >= MIN_SCORE_WITH_NUMBER
    ):
        return LexicalMatch(score, tuple(shared_terms[:12]), "Shared names and the same figures appear in both reports.")
    return None


def _match_story_union(new: ArticleDoc, story_docs: list[ArticleDoc], index: LexicalIndex) -> LexicalMatch | None:
    """Compare a new article with everything the story already says, with stricter limits.

    Short headlines often share too few words with any single report, but share
    several with the story as a whole (teams, venue, officials named elsewhere).
    """
    if len(story_docs) < 2:
        return None
    union_head = frozenset().union(*(doc.head for doc in story_docs))
    union_body = frozenset().union(*(doc.body for doc in story_docs))
    shared = new.body & union_body
    shared_words = sorted(t for t in shared if not t.isdigit())
    # The headline itself must name at least two of the story's terms; otherwise a
    # short unrelated article swallows the story's whole vocabulary by accident.
    head_shared = [t for t in (new.head & union_head) if not t.isdigit()]
    if len(shared_words) < UNION_MIN_SHARED_TERMS or len(head_shared) < UNION_MIN_HEAD_TERMS:
        return None
    denominator = min(index.total(new.body), index.total(union_body))
    score = index.total(shared) / denominator if denominator else 0.0
    if score < UNION_MIN_SCORE:
        return None
    return LexicalMatch(score, tuple(sorted(shared)[:12]), "The report shares distinctive terms with the story's coverage so far.")


def best_story_match(
    new: ArticleDoc,
    story_docs: list[ArticleDoc],
    index: LexicalIndex,
) -> LexicalMatch | None:
    best: LexicalMatch | None = None
    for old in story_docs[:MAX_ARTICLES_PER_STORY]:
        match = match_documents(new, old, index)
        if match and (best is None or match.score > best.score):
            best = match
    return best or _match_story_union(new, story_docs[:MAX_ARTICLES_PER_STORY], index)

