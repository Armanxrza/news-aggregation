"""SajhaNews FastAPI application — Nepal news intelligence API."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import re
from typing import Any, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session, joinedload

import config
import database
import jobs
from auth_routes import router as auth_router
from database import (
    AnalysisRun,
    Article,
    Claim,
    CrawlRun,
    Source,
    Story,
    StoryCorrection,
    _json_dumps,
    _json_loads,
)
from deps import get_db, require_admin
from scripts.seed import seed_demo_story, seed_eval_pairs, seed_sources
from services.claims import analyze_article_claims
from services.nepal import ensure_entity_file
from services.same_event import event_score, focus_coverage
from services.bias import analyze_political_bias
from services.framing import (
    active_model_name,
    analyze_government_framing,
    desk_metrics,
    framing_to_bias_pcts,
)
from services.importance import story_importance
from services.clustering import rebuild_story_embedding
from services.event_intelligence import extract_event_frame

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger("sajhanews")

database.init_db()

app = FastAPI(
    title="SajhaNews API",
    version=config.APP_VERSION,
    description="Nepal-focused news intelligence: aggregation, clustering, framing, claims.",
)

crawl_task = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS or ["http://localhost:3000"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)

AUTO_CRAWL_POLL_SECONDS = 30


async def auto_crawl_loop():
    """Wake periodically; crawl only when the admin's Auto Crawl switch is on and due."""
    await asyncio.sleep(10)
    while True:
        try:
            await asyncio.to_thread(jobs.run_auto_crawl_if_due)
        except Exception:  # noqa: BLE001 - the loop must survive a failed crawl
            logger.exception("Auto crawl tick failed")
        await asyncio.sleep(AUTO_CRAWL_POLL_SECONDS)


@app.on_event("startup")
async def start_background_services():
    global crawl_task
    # Seed only the source catalog at runtime. The build container is ephemeral,
    # and production must not receive the curated demo articles from scripts.seed.
    db = database.SessionLocal()
    try:
        created, updated = seed_sources(db)
        logger.info("Source catalog ready (%s created, %s updated)", created, updated)
    finally:
        db.close()

    crawl_task = asyncio.create_task(auto_crawl_loop())


@app.on_event("shutdown")
async def stop_background_services():
    if crawl_task:
        crawl_task.cancel()


# ── Schemas ──────────────────────────────────────────────────────────────────

class SourceCreate(BaseModel):
    name: str
    domain: str
    rss_url: Optional[str] = None
    language: Optional[str] = "en"
    category: Optional[str] = "Nepal"
    ownership_notes: Optional[str] = None
    transparency_notes: Optional[str] = None
    perspective_label: Optional[str] = "not_independently_rated"
    perspective_evidence: Optional[str] = None
    default_bias: Optional[float] = None  # legacy ignored for public ideology


class SourceUpdate(BaseModel):
    name: Optional[str] = None
    rss_url: Optional[str] = None
    language: Optional[str] = None
    is_active: Optional[bool] = None
    category: Optional[str] = None
    ownership_notes: Optional[str] = None
    transparency_notes: Optional[str] = None
    perspective_label: Optional[str] = None
    perspective_evidence: Optional[str] = None


class MergeStoriesBody(BaseModel):
    source_story_id: int
    target_story_id: int
    note: Optional[str] = None


class SplitStoryBody(BaseModel):
    story_id: int
    article_ids: list[int] = Field(min_length=1)
    note: Optional[str] = None


class MoveArticleBody(BaseModel):
    target_story_id: int
    note: Optional[str] = None


class StoryMetadataCorrection(BaseModel):
    ai_headline: Optional[str] = Field(default=None, min_length=1, max_length=512)
    ai_summary: Optional[str] = Field(default=None, max_length=4000)
    topic: Optional[str] = Field(default=None, max_length=255)
    note: Optional[str] = None


class ArticleStanceCorrection(BaseModel):
    label: Literal["government_critical", "government_neutral", "government_supportive"]
    evidence: str = Field(min_length=3, max_length=2000)
    note: Optional[str] = None


# ── Helpers ──────────────────────────────────────────────────────────────────

FRAMING_BUCKETS = (
    "government_critical",
    "government_neutral",
    "government_supportive",
    "insufficient_evidence",
    "analysis_unavailable",
    "unclassified",
)


def framing_counts_for_articles(articles: list[Any]) -> dict[str, int]:
    counts = {k: 0 for k in FRAMING_BUCKETS}
    for article in articles:
        label, _scores = _ensure_article_framing(article)
        if label in counts:
            counts[label] += 1
        else:
            counts["government_neutral"] += 1
    return counts


def _ensure_article_framing(article: Any, *, persist: bool = False) -> tuple[str, dict[str, float]]:
    """Return cached, versioned per-article government stance."""
    stored = _json_loads(getattr(article, "framing_scores_json", None), None)
    label = getattr(article, "government_framing", None)
    method = getattr(article, "framing_method", None) or ""
    corrected = bool(getattr(article, "framing_is_corrected", False))
    if (
        isinstance(stored, dict)
        and {"critical", "neutral", "supportive"} <= set(stored.keys())
        and label in {"government_critical", "government_neutral", "government_supportive"}
        and (method.startswith("stance-v4") or corrected)
    ):
        return label, {
            "critical": float(stored["critical"]),
            "neutral": float(stored["neutral"]),
            "supportive": float(stored["supportive"]),
        }

    text = f"{getattr(article, 'original_headline', '') or ''}\n{getattr(article, 'content_text', '') or ''}"
    result = analyze_government_framing(text, lexical_only=True)
    label = result["label"]
    scores = result.get("scores") or {"critical": 0.0, "neutral": 1.0, "supportive": 0.0}

    if persist and isinstance(article, Article):
        article.government_framing = label
        article.framing_confidence = result.get("confidence")
        article.framing_evidence = result.get("evidence")
        article.framing_model = result.get("model")
        article.framing_method = result.get("method")
        article.framing_scores_json = _json_dumps(scores)
    else:
        try:
            article.government_framing = label
            article.framing_scores_json = _json_dumps(scores)
        except Exception:  # noqa: BLE001
            pass
    return label, scores


def _ensure_article_bias(article: Any, *, persist: bool = False, lexical_only: bool = True) -> str:
    """Legacy L/C/R helper (kept for admin/analytics)."""
    label = getattr(article, "political_bias", None)
    if label in {"left", "center", "right"}:
        return label
    text = f"{getattr(article, 'original_headline', '') or ''}\n{getattr(article, 'content_text', '') or ''}"
    result = analyze_political_bias(text, lexical_only=lexical_only)
    label = result["label"]
    if persist and isinstance(article, Article):
        article.political_bias = label
        article.bias_confidence = result.get("confidence")
        article.bias_evidence = result.get("evidence")
        article.bias_model = result.get("model")
        article.ai_bias_score = result.get("score")
    elif not isinstance(article, Article):
        article.political_bias = label
    return label


def story_to_dto(
    story: Story,
    articles: list[Article] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    articles = articles if articles is not None else list(story.articles or [])
    if meta is None:
        articles, meta = focus_coverage(articles, story.ai_headline, story.cluster_method)
    sources = sorted({a.source.name for a in articles if a.source})
    independent_articles = [a for a in articles if not getattr(a, "duplicate_of_id", None)]
    independent_source_ids = {a.source_id for a in independent_articles if getattr(a, "source_id", None) is not None}
    languages = sorted({
        (a.language or a.detected_language or (a.source.language if a.source else None) or "unknown")
        for a in articles
    })
    thumbs = [a.thumbnail_url for a in articles if a.thumbnail_url]
    thumbs.sort(key=lambda u: (0 if "/240/" in (u or "") else 1, len(u or "")), reverse=True)
    latest = max((a.published_at for a in articles if a.published_at), default=story.created_at)

    # Soft government-POV mix averaged across outlets (variable per story)
    score_rows: list[dict[str, float]] = []
    source_bias = []
    seen_sources: set[str] = set()
    for a in articles:
        label, scores = _ensure_article_framing(a)
        score_rows.append(scores)
        name = a.source.name if getattr(a, "source", None) else None
        if name and name not in seen_sources:
            seen_sources.add(name)
            source_bias.append({
                "source": name,
                "pov": label.replace("government_", ""),
                "scores": {
                    "critical": round(100 * scores["critical"]),
                    "neutral": round(100 * scores["neutral"]),
                    "supportive": round(100 * scores["supportive"]),
                },
            })
    gov_pcts = framing_to_bias_pcts(score_rows)
    framing_counts = framing_counts_for_articles(articles)
    event_frame = _json_loads(story.event_frame_json, None)
    if not isinstance(event_frame, dict):
        event_frame = extract_event_frame(story.ai_headline or "")
    related_ids = _json_loads(story.related_stories_json, []) or []
    importance = story_importance(
        articles,
        latest=latest,
        frame=event_frame,
        topic=story.topic,
    )

    coverage_sufficient = bool(meta.get("coverage_sufficient"))
    payload = {
        "id": story.id,
        "ai_headline": meta.get("headline") or story.ai_headline,
        "ai_summary": story.ai_summary,
        "topic": story.topic,
        # Mapped: left=Critical of gov, center=Neutral, right=Supportive of gov
        "bias_left_pct": gov_pcts["bias_left_pct"] if coverage_sufficient else None,
        "bias_center_pct": gov_pcts["bias_center_pct"] if coverage_sufficient else None,
        "bias_right_pct": gov_pcts["bias_right_pct"] if coverage_sufficient else None,
        "bias_axis": "government_pov",
        "gov_counts": {
            "critical": gov_pcts["gov_critical"] if coverage_sufficient else 0,
            "neutral": gov_pcts["gov_neutral"] if coverage_sufficient else 0,
            "supportive": gov_pcts["gov_supportive"] if coverage_sufficient else 0,
        },
        "source_bias": source_bias[:8] if coverage_sufficient else [],
        "created_at": (latest or story.created_at).isoformat() if (latest or story.created_at) else None,
        "source_count": len(independent_source_ids),
        "article_count": len(articles),
        "source_diversity": {
            "independent_sources": len(independent_source_ids),
            "syndicated_articles": sum(1 for a in articles if getattr(a, "duplicate_of_id", None)),
        },
        "thumbnail_url": thumbs[0] if thumbs else None,
        "sources": sources,
        "languages": [l for l in languages if l],
        "framing_counts": framing_counts,
        "cluster_method": story.cluster_method,
        "cluster_confidence": story.cluster_confidence,
        "coverage_sufficient": coverage_sufficient,
        "omitted_unrelated": int(meta.get("omitted") or 0),
        "bias_note": meta.get("bias_note"),
        "cluster_relationship": story.cluster_relationship,
        "cluster_evidence": _json_loads(story.cluster_evidence_json, {}) or {},
        "event_identity": {
            "action": event_frame.get("action_family"),
            "actors": event_frame.get("actors", []),
            "locations": event_frame.get("locations", []),
            "objects": event_frame.get("objects", []),
            "time_markers": event_frame.get("event_markers", []),
        },
        "related_story_ids": related_ids,
        "importance_score": importance,
    }
    return payload


def article_to_dto(article: Article) -> dict[str, Any]:
    snippet = (article.content_text or "")[:280]
    return {
        "id": article.id,
        "source_name": article.source.name if article.source else "Unknown",
        "source_domain": article.source.domain if article.source else "",
        "source_language": (
            article.language
            or article.detected_language
            or (article.source.language if article.source else None)
            or "en"
        ),
        "source_bias": None,
        "perspective_label": article.source.perspective_label if article.source else None,
        "original_headline": article.original_headline,
        "url": article.url,
        "thumbnail_url": article.thumbnail_url,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "snippet": snippet or None,
        "political_bias": _ensure_article_bias(article),
        "bias_confidence": article.bias_confidence,
        "bias_evidence": article.bias_evidence,
        "bias_model": article.bias_model,
        "government_framing": _ensure_article_framing(article, persist=True)[0],
        "framing_confidence": article.framing_confidence,
        "framing_model": article.framing_model,
        "framing_evidence": article.framing_evidence,
        "framing_method": article.framing_method,
        "framing_scores": _json_loads(article.framing_scores_json, None),
        "entities": _json_loads(article.entities_json, []),
        "entities_model": article.entities_model,
        "topics": _json_loads(article.topics_json, []),
        "signals": _json_loads(article.signals_json, {}),
        "editorial_context": _json_loads(article.editorial_json, {}),
        "duplicate_kind": article.duplicate_kind,
        "is_syndicated_duplicate": bool(article.duplicate_of_id),
        "analysis_status": article.analysis_status,
    }


def claim_to_dto(claim: Claim) -> dict[str, Any]:
    evidence = _json_loads(claim.evidence_json, {})
    return {
        "id": claim.id,
        "article_id": claim.article_id,
        "story_id": claim.story_id,
        "claim_text": claim.claim_text,
        "status": claim.status,
        "confidence": claim.confidence,
        "evidence": evidence,
        "model": claim.model,
        "created_at": claim.created_at.isoformat() if claim.created_at else None,
    }


def source_to_dto(source: Source, db: Session | None = None) -> dict[str, Any]:
    framing = None
    if db is not None:
        rows = (
            db.query(Article.government_framing, func.count(Article.id))
            .filter(Article.source_id == source.id)
            .group_by(Article.government_framing)
            .all()
        )
        framing = { (label or "unclassified"): count for label, count in rows }
    return {
        "id": source.id,
        "name": source.name,
        "domain": source.domain,
        "rss_url": source.rss_url,
        "default_bias": None,
        "language": source.language,
        "is_active": source.is_active,
        "category": source.category,
        "ownership_notes": source.ownership_notes,
        "transparency_notes": source.transparency_notes,
        "perspective_label": source.perspective_label or "not_independently_rated",
        "perspective_confidence": source.perspective_confidence,
        "perspective_evidence": source.perspective_evidence,
        "last_crawl_at": source.last_crawl_at.isoformat() if source.last_crawl_at else None,
        "last_crawl_status": source.last_crawl_status,
        "last_error": source.last_error,
        "article_count": source.article_count or 0,
        "framing_history": framing,
    }


# ── Routes ───────────────────────────────────────────────────────────────────

@app.get("/")
@app.get("/api")
@app.get("/api/")
def root():
    return {
        "status": "online",
        "service": "SajhaNews API",
        "version": config.APP_VERSION,
        "docs": "/docs",
        "features": [
            "rss_ingestion",
            "multilingual_event_identity",
            "event_relationship_reranking",
            "government_stance",
            "editorial_emotion_signals",
            "story_timeline_and_importance",
            "claim_assistance",
            "source_profiles",
            "analytics",
        ],
        "models": {
            "framing": active_model_name(),
            "embedding": config.HF_EMBEDDING_MODEL if config.EMBEDDING_ENABLED else "local-hash-tfidf-fallback-v1",
            "embedding_enabled": config.EMBEDDING_ENABLED,
            "framing_enabled": config.FRAMING_ENABLED,
            "nepal_finetuned": bool(config.FINETUNED_MODEL_PATH),
            "framing_metrics": desk_metrics(),
        },
    }


@app.get("/api/health")
@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        # Keep Render's readiness check cheap even as the database grows.
        db.execute(text("SELECT 1"))
        return {
            "ok": True,
            "status": "ok",
            "database": "up",
            "scheduler": config.ENABLE_CRAWL_SCHEDULER,
        }
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/sources")
@app.get("/sources")
def list_sources(db: Session = Depends(get_db)):
    sources = db.query(Source).order_by(Source.name.asc()).all()
    return [source_to_dto(s, db) for s in sources]


@app.get("/api/sources/{source_id}")
@app.get("/sources/{source_id}")
def get_source(source_id: int, db: Session = Depends(get_db)):
    source = db.query(Source).filter(Source.id == source_id).first()
    if not source:
        raise HTTPException(404, "Source not found")
    recent = (
        db.query(Article)
        .options(joinedload(Article.source))
        .filter(Article.source_id == source_id)
        .order_by(Article.published_at.desc().nullslast())
        .limit(20)
        .all()
    )
    dto = source_to_dto(source, db)
    dto["recent_articles"] = [article_to_dto(a) for a in recent]
    return dto


@app.post("/api/sources")
@app.post("/sources")
def create_source(
    payload: SourceCreate,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    if db.query(Source).filter(Source.domain == payload.domain).first():
        raise HTTPException(400, "Domain already exists")
    source = Source(
        name=payload.name,
        domain=payload.domain,
        rss_url=payload.rss_url,
        language=payload.language or "en",
        category=payload.category,
        ownership_notes=payload.ownership_notes,
        transparency_notes=payload.transparency_notes,
        perspective_label=payload.perspective_label,
        perspective_evidence=payload.perspective_evidence,
        is_active=True,
        default_bias=None,
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return source_to_dto(source, db)


@app.patch("/api/sources/{source_id}")
@app.patch("/sources/{source_id}")
def update_source(
    source_id: int,
    payload: SourceUpdate,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    source = db.query(Source).filter(Source.id == source_id).first()
    if not source:
        raise HTTPException(404, "Source not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(source, field, value)
    db.commit()
    db.refresh(source)
    return source_to_dto(source, db)


@app.delete("/api/sources/{source_id}")
@app.delete("/sources/{source_id}")
def delete_source(
    source_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    source = db.query(Source).filter(Source.id == source_id).first()
    if not source:
        raise HTTPException(404, "Source not found")
    article_count = db.query(Article).filter(Article.source_id == source_id).count()
    if article_count:
        source.is_active = False
        db.commit()
        return {"message": "Source deactivated (has articles)", "id": source_id}
    db.delete(source)
    db.commit()
    return {"message": "Source deleted", "id": source_id}


@app.get("/api/stats")
@app.get("/stats")
def stats(db: Session = Depends(get_db)):
    return {
        "total_stories": db.query(func.count(Story.id)).scalar() or 0,
        "total_articles": db.query(func.count(Article.id)).scalar() or 0,
        "total_sources": db.query(func.count(Source.id)).scalar() or 0,
        "active_sources": db.query(func.count(Source.id)).filter(Source.is_active.is_(True)).scalar() or 0,
        "nepali_sources": db.query(func.count(Source.id)).filter(Source.language == "ne").scalar() or 0,
        "claims": db.query(func.count(Claim.id)).scalar() or 0,
        "crawl_runs": db.query(func.count(CrawlRun.id)).scalar() or 0,
    }


@app.get("/api/topics")
@app.get("/topics")
def topics(db: Session = Depends(get_db)):
    rows = (
        db.query(Story.topic, func.count(Story.id))
        .filter(Story.topic.isnot(None))
        .group_by(Story.topic)
        .order_by(func.count(Story.id).desc())
        .all()
    )
    return [{"topic": topic, "count": count} for topic, count in rows if topic]


@app.get("/api/coverage-distribution")
@app.get("/coverage-distribution")
def coverage_distribution(db: Session = Depends(get_db)):
    articles = db.query(Article).all()
    counts = framing_counts_for_articles(articles)
    classified = (
        counts["government_critical"]
        + counts["government_neutral"]
        + counts["government_supportive"]
    )
    today = datetime.datetime.utcnow().date()
    today_articles = sum(
        1 for a in articles if a.published_at and a.published_at.date() == today
    )
    latest = max((a.published_at for a in articles if a.published_at), default=None)
    # Backward-compatible nested counts for older frontend
    legacy_counts = {
        "government_critical": counts["government_critical"],
        "government_neutral": counts["government_neutral"],
        "government_supportive": counts["government_supportive"],
        "unclassified": (
            counts["unclassified"]
            + counts["insufficient_evidence"]
            + counts["analysis_unavailable"]
        ),
        "insufficient_evidence": counts["insufficient_evidence"],
        "analysis_unavailable": counts["analysis_unavailable"],
    }
    bias_counts = {"left": 0, "center": 0, "right": 0}
    for a in articles:
        lab = _ensure_article_bias(a, persist=False, lexical_only=True)
        bias_counts[lab] = bias_counts.get(lab, 0) + 1

    return {
        "total_articles": len(articles),
        "classified_articles": classified,
        "today_articles": today_articles,
        "latest_published_at": latest.isoformat() if latest else None,
        "counts": legacy_counts,
        "bias_counts": bias_counts,
    }


@app.get("/api/stories")
@app.get("/stories")
def list_stories(
    topic: Optional[str] = None,
    lang: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    min_sources: int = Query(1, ge=1),
    db: Session = Depends(get_db),
):
    # Prefetch article aggregates to avoid N+1 and full ORM graph for every story.
    # Only a short lead of each article is read and only the recent window is
    # scanned, so the free-tier instance stays fast as the archive grows.
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=config.FEED_MAX_AGE_DAYS)
    article_rows = (
        db.query(
            Article.story_id,
            Article.source_id,
            Article.published_at,
            Article.thumbnail_url,
            Article.language,
            Article.detected_language,
            Article.government_framing,
            Article.political_bias,
            Article.original_headline,
            func.substr(Article.content_text, 1, 500).label("content_text"),
            Article.duplicate_of_id,
            Source.name.label("source_name"),
            Source.language.label("source_language"),
        )
        .join(Source, Source.id == Article.source_id)
        .filter(Article.story_id.isnot(None))
        .filter(or_(Article.published_at.is_(None), Article.published_at >= cutoff))
        .all()
    )
    by_story: dict[int, list[Any]] = {}
    for row in article_rows:
        by_story.setdefault(row.story_id, []).append(row)

    q = db.query(Story)
    if topic and topic.lower() != "all":
        q = q.filter(Story.topic.ilike(topic))
    if search and search.strip():
        q = q.filter(Story.ai_headline.ilike(f"%{search.strip()}%"))
    stories = q.all()

    results: list[dict[str, Any]] = []
    search_l = (search or "").strip().casefold()
    for story in stories:
        rows = by_story.get(story.id, [])
        if not rows:
            continue
        if lang and lang.lower() != "all":
            rows = [
                r for r in rows
                if (r.language or r.detected_language or r.source_language or "") == lang
            ]
            if not rows:
                continue
        class _A:
            pass

        articles_proxy = []
        for r in rows:
            a = _A()
            a.source_id = r.source_id
            a.published_at = r.published_at
            a.thumbnail_url = r.thumbnail_url
            a.language = r.language
            a.detected_language = r.detected_language
            a.government_framing = r.government_framing
            a.political_bias = r.political_bias
            a.original_headline = r.original_headline
            a.content_text = (r.content_text or "")[:500]
            a.duplicate_of_id = r.duplicate_of_id
            a.duplicate_kind = None
            src = _A()
            src.name = r.source_name
            src.language = r.source_language
            a.source = src
            articles_proxy.append(a)

        articles_proxy, meta = focus_coverage(
            articles_proxy, story.ai_headline, story.cluster_method
        )
        if search_l:
            hay = " ".join(
                [meta.get("headline") or story.ai_headline or ""]
                + [getattr(a, "original_headline", "") or "" for a in articles_proxy]
            ).casefold()
            if search_l not in hay:
                continue
        # Count independent outlets, matching the `source_count` shown on the card.
        independent_sources = {
            a.source_id for a in articles_proxy if not getattr(a, "duplicate_of_id", None)
        }
        if len(independent_sources) < min_sources:
            continue

        dto = story_to_dto(story, articles_proxy, meta)
        results.append(dto)

    def _nepal_rank(s: dict[str, Any]) -> int:
        topic = (s.get("topic") or "").casefold()
        langs = s.get("languages") or []
        headline = s.get("ai_headline") or ""
        score = 0
        if topic == "nepal":
            score += 3
        elif topic in {"politics", "disaster", "business"}:
            score += 2
        elif topic == "world":
            score -= 2
        if "ne" in langs or "ne-rom" in langs:
            score += 1
        if re.search(r"nepal|नेपाल|काठमाडौं|kathmandu", headline, re.I):
            score += 1
        return score

    # Nepal bucket first, then multi-source, then newest
    results.sort(
        key=lambda s: (
            s["importance_score"],
            1 if _nepal_rank(s) > 0 else 0,
            _nepal_rank(s),
            s.get("created_at") or "",
        ),
        reverse=True,
    )
    total = len(results)
    page = results[skip : skip + limit]
    return {
        "items": page,
        "total": total,
        "skip": skip,
        "limit": limit,
        "has_more": skip + limit < total,
    }


@app.get("/api/stories/{story_id}")
@app.get("/stories/{story_id}")
def get_story(story_id: int, db: Session = Depends(get_db)):
    story = (
        db.query(Story)
        .options(joinedload(Story.articles).joinedload(Article.source))
        .filter(Story.id == story_id)
        .first()
    )
    if not story:
        raise HTTPException(404, "Story not found")
    articles = sorted(
        story.articles or [],
        key=lambda a: (a.published_at.replace(tzinfo=None) if a.published_at and a.published_at.tzinfo else a.published_at) or datetime.datetime.min,
        reverse=True,
    )
    articles, meta = focus_coverage(articles, story.ai_headline, story.cluster_method)
    dto = story_to_dto(story, articles, meta)
    dto["articles"] = [article_to_dto(a) for a in articles]
    dto["timeline"] = [
        {
            "published_at": a.published_at.isoformat() if a.published_at else None,
            "source": a.source.name if a.source else "Unknown",
            "headline": a.original_headline,
            "url": a.url,
            "is_syndicated_duplicate": bool(a.duplicate_of_id),
        }
        for a in sorted(articles, key=lambda item: (item.published_at.replace(tzinfo=None) if item.published_at and item.published_at.tzinfo else item.published_at) or datetime.datetime.min)
    ]
    related_ids = dto.get("related_story_ids") or []
    if related_ids:
        related_rows = db.query(Story.id, Story.ai_headline, Story.topic).filter(Story.id.in_(related_ids)).all()
        dto["related_stories"] = [
            {"id": row.id, "ai_headline": row.ai_headline, "topic": row.topic}
            for row in related_rows
        ]
    else:
        dto["related_stories"] = []

    # Headline comparison matrix
    comparison = []
    for a in articles:
        label, scores = _ensure_article_framing(a, persist=True)
        comparison.append({
            "source": a.source.name if a.source else "Unknown",
            "language": a.language or a.detected_language or (a.source.language if a.source else None),
            "headline": a.original_headline,
            "framing": label,
            "bias": label.replace("government_", ""),
            "scores": {
                "critical": round(100 * scores["critical"]),
                "neutral": round(100 * scores["neutral"]),
                "supportive": round(100 * scores["supportive"]),
            },
            "url": a.url,
        })
    dto["headline_comparison"] = comparison
    db.commit()

    kept_ids = {a.id for a in articles}
    claims = db.query(Claim).filter(Claim.story_id == story_id).all()
    dto["claims"] = [
        claim_to_dto(c) for c in claims if c.article_id in kept_ids
    ]

    # Coverage gap: outlets in registry not covering this story
    covering = {a.source_id for a in articles}
    all_active = db.query(Source).filter(Source.is_active.is_(True)).all()
    dto["coverage_gap"] = [
        {"id": s.id, "name": s.name, "domain": s.domain, "language": s.language}
        for s in all_active
        if s.id not in covering
    ][:40]
    dto["methodology_note"] = (
        "Coverage gap lists active registered outlets without an article in this cluster. "
        "It is an observable registry gap, not a judgment that an outlet 'should' have covered the event."
    )
    return dto


@app.get("/api/search")
@app.get("/search")
def search(
    q: str = Query(..., min_length=1),
    lang: Optional[str] = None,
    limit: int = Query(30, ge=1, le=100),
    min_sources: int = Query(1, ge=1),
    db: Session = Depends(get_db),
):
    term = f"%{q.strip()}%"
    article_q = (
        db.query(Article)
        .options(joinedload(Article.source), joinedload(Article.story))
        .filter(
            or_(
                Article.original_headline.ilike(term),
                Article.content_text.ilike(term),
            )
        )
    )
    if lang and lang.lower() != "all":
        article_q = article_q.filter(
            or_(Article.language == lang, Article.detected_language == lang)
        )
    articles = article_q.order_by(Article.published_at.desc().nullslast()).limit(limit).all()

    story_q = db.query(Story).filter(Story.ai_headline.ilike(term)).limit(limit).all()
    story_dtos = [story_to_dto(s) for s in story_q]
    return {
        "query": q,
        "stories": [s for s in story_dtos if s["source_count"] >= min_sources],
        "articles": [article_to_dto(a) for a in articles],
    }


@app.get("/api/analytics/overview")
@app.get("/analytics/overview")
def analytics_overview(db: Session = Depends(get_db)):
    articles = db.query(Article).all()
    sources = db.query(Source).all()
    by_lang: dict[str, int] = {}
    by_topic: dict[str, int] = {}
    for a in articles:
        lang = a.language or a.detected_language or "unknown"
        by_lang[lang] = by_lang.get(lang, 0) + 1
        for topic in _json_loads(a.topics_json, []) or []:
            by_topic[topic] = by_topic.get(topic, 0) + 1

    framing = framing_counts_for_articles(articles)
    claim_rows = (
        db.query(Claim.status, func.count(Claim.id)).group_by(Claim.status).all()
    )
    last_crawl = db.query(CrawlRun).order_by(CrawlRun.started_at.desc()).first()
    return {
        "articles_by_language": by_lang,
        "articles_by_topic": dict(sorted(by_topic.items(), key=lambda x: -x[1])[:15]),
        "framing": framing,
        "claims_by_status": {status: count for status, count in claim_rows},
        "sources_active": sum(1 for s in sources if s.is_active),
        "sources_total": len(sources),
        "last_crawl": {
            "id": last_crawl.id,
            "started_at": last_crawl.started_at.isoformat() if last_crawl and last_crawl.started_at else None,
            "status": last_crawl.status if last_crawl else None,
            "articles_new": last_crawl.articles_new if last_crawl else None,
            "feeds_failed": last_crawl.feeds_failed if last_crawl else None,
        } if last_crawl else None,
    }


@app.get("/api/claims")
@app.get("/claims")
def list_claims(
    status: Optional[str] = None,
    story_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(Claim).order_by(Claim.created_at.desc())
    if status:
        q = q.filter(Claim.status == status)
    if story_id:
        q = q.filter(Claim.story_id == story_id)
    return [claim_to_dto(c) for c in q.limit(limit).all()]


@app.post("/api/stories/{story_id}/analyze-claims")
@app.post("/stories/{story_id}/analyze-claims")
def analyze_story_claims(
    story_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    story = (
        db.query(Story)
        .options(joinedload(Story.articles))
        .filter(Story.id == story_id)
        .first()
    )
    if not story:
        raise HTTPException(404, "Story not found")
    run = AnalysisRun(kind="claims", status="running", model="embedding-crosscheck-v1")
    db.add(run)
    db.commit()
    total = 0
    for article in story.articles or []:
        analyze_article_claims(db, article, replace=True)
        total += 1
    run.status = "completed"
    run.finished_at = datetime.datetime.utcnow()
    run.items_processed = total
    db.commit()
    claims = db.query(Claim).filter(Claim.story_id == story_id).all()
    return {"processed_articles": total, "claims": [claim_to_dto(c) for c in claims]}


class FramingPreviewIn(BaseModel):
    text: str


@app.get("/api/framing/model")
def framing_model_info():
    metrics = desk_metrics()
    return {
        "model": active_model_name(),
        "task": "government_framing",
        "labels": ["government_critical", "government_neutral", "government_supportive"],
        "nepal_finetuned": bool(config.FINETUNED_MODEL_PATH),
        "metrics": metrics,
    }


def _lookup_article(db: Session, text: str) -> Article | None:
    urls = re.findall(r"https?://[^\s<>\"']+", text)
    for raw in urls:
        url = raw.rstrip(".,);]")
        hit = (
            db.query(Article)
            .options(joinedload(Article.source), joinedload(Article.story))
            .filter(Article.url == url)
            .first()
        )
        if hit:
            return hit
    rows = (
        db.query(Article)
        .options(joinedload(Article.source), joinedload(Article.story))
        .order_by(Article.id.desc())
        .limit(2500)
        .all()
    )
    best: Article | None = None
    best_score = 0.0
    for article in rows:
        score = event_score(text, article.original_headline or "")
        if score > best_score:
            best_score = score
            best = article
    return best


@app.post("/api/framing/preview")
def framing_preview(payload: FramingPreviewIn, db: Session = Depends(get_db)):
    text = (payload.text or "").strip()
    if len(text) < 12:
        raise HTTPException(400, "Enter at least a short sentence.")
    if len(text) > 4000:
        raise HTTPException(400, "Text is too long for a preview.")

    missing = {
        "found": False,
        "message": "The news coverage is not found. Please paste the news link.",
        "story_id": None,
        "headline": None,
        "sources": [],
        "source_count": 0,
        "coverage_sufficient": False,
        "omitted_unrelated": 0,
        "label": None,
        "scores": None,
    }
    article = _lookup_article(db, text)
    if article is None or article.story_id is None:
        return missing

    story = (
        db.query(Story)
        .options(joinedload(Story.articles).joinedload(Article.source))
        .filter(Story.id == article.story_id)
        .first()
    )
    if story is None:
        return missing

    focused, meta = focus_coverage(list(story.articles or []), story.ai_headline, story.cluster_method)
    if not focused:
        return missing
    if article.id not in {item.id for item in focused}:
        source_name = article.source.name if article.source else None
        return {
            "found": True,
            "message": "The news is in the desk. Not enough related coverage to show bias.",
            "story_id": None,
            "headline": article.original_headline,
            "sources": [source_name] if source_name else [],
            "source_count": 1,
            "coverage_sufficient": False,
            "omitted_unrelated": 0,
            "label": None,
            "scores": None,
        }

    score_rows: list[dict[str, float]] = []
    labels: list[str] = []
    for item in focused:
        label, scores = _ensure_article_framing(item, persist=False)
        labels.append(label)
        score_rows.append(scores)
    sources = sorted({item.source.name for item in focused if item.source})
    sufficient = bool(meta.get("coverage_sufficient"))
    if sufficient:
        pcts = framing_to_bias_pcts(score_rows)
        label = max(set(labels), key=labels.count) if labels else None
        message = "The news is in the desk. This is the rating from the outlets on that story."
        scores_out = {
            "critical": pcts["bias_left_pct"],
            "neutral": pcts["bias_center_pct"],
            "supportive": pcts["bias_right_pct"],
        }
    else:
        label = None
        scores_out = None
        message = "The news is in the desk. Not enough related coverage to show bias."
    return {
        "found": True,
        "message": message,
        "story_id": story.id,
        "headline": meta.get("headline") or story.ai_headline,
        "sources": sources,
        "source_count": len({item.source_id for item in focused}),
        "coverage_sufficient": sufficient,
        "omitted_unrelated": int(meta.get("omitted") or 0),
        "label": label,
        "scores": scores_out,
    }


@app.post("/api/articles/{article_id}/analyze-framing")
@app.post("/articles/{article_id}/analyze-framing")
def analyze_article_framing(
    article_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    article = db.query(Article).filter(Article.id == article_id).first()
    if not article:
        raise HTTPException(404, "Article not found")
    result = analyze_government_framing(
        f"{article.original_headline}\n{article.content_text or ''}"
    )
    article.government_framing = result["label"]
    article.framing_confidence = result.get("confidence")
    article.framing_model = result.get("model")
    article.framing_evidence = result.get("evidence")
    article.framing_method = result.get("method")
    article.framing_scores_json = _json_dumps(result.get("scores"))
    article.framing_is_corrected = False
    db.commit()
    return article_to_dto(article)


@app.post("/api/articles/{article_id}/stance-correction")
def correct_article_stance(
    article_id: int,
    body: ArticleStanceCorrection,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    article = db.query(Article).filter(Article.id == article_id).first()
    if not article:
        raise HTTPException(404, "Article not found")
    previous = article.government_framing
    score_key = body.label.removeprefix("government_")
    scores = {"critical": 0.0, "neutral": 0.0, "supportive": 0.0}
    scores[score_key] = 1.0
    article.government_framing = body.label
    article.framing_confidence = 1.0
    article.framing_model = "human-correction"
    article.framing_method = "stance-v4-human-correction"
    article.framing_evidence = body.evidence
    article.framing_scores_json = _json_dumps(scores)
    article.framing_is_corrected = True
    db.add(StoryCorrection(
        action="stance",
        source_story_id=article.story_id,
        target_story_id=article.story_id,
        article_ids_json=json.dumps([article.id]),
        correction_data_json=_json_dumps({"before": previous, "after": body.label, "evidence": body.evidence}),
        note=body.note,
    ))
    db.commit()
    return article_to_dto(article)


@app.patch("/api/stories/{story_id}/correction")
def correct_story_metadata(
    story_id: int,
    body: StoryMetadataCorrection,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    story = db.query(Story).filter(Story.id == story_id).first()
    if not story:
        raise HTTPException(404, "Story not found")
    changed = {
        key: value for key, value in body.model_dump(exclude_none=True).items()
        if key in {"ai_headline", "ai_summary", "topic"}
    }
    if not changed:
        raise HTTPException(400, "Provide a corrected headline, summary, or topic")
    before = {key: getattr(story, key) for key in changed}
    for key, value in changed.items():
        setattr(story, key, value.strip() if isinstance(value, str) else value)
    if "ai_headline" in changed:
        story.title_is_corrected = True
    if "ai_summary" in changed:
        story.summary_is_corrected = True
    db.add(StoryCorrection(
        action="metadata",
        source_story_id=story.id,
        target_story_id=story.id,
        correction_data_json=_json_dumps({"before": before, "after": changed}),
        note=body.note,
    ))
    db.commit()
    db.refresh(story)
    return story_to_dto(story)


@app.post("/api/stories/merge")
@app.post("/stories/merge")
def merge_stories(
    body: MergeStoriesBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    if body.source_story_id == body.target_story_id:
        raise HTTPException(400, "Stories must differ")
    source = db.query(Story).filter(Story.id == body.source_story_id).first()
    target = db.query(Story).filter(Story.id == body.target_story_id).first()
    if not source or not target:
        raise HTTPException(404, "Story not found")
    source_article_ids = [row[0] for row in db.query(Article.id).filter(Article.story_id == source.id).all()]
    moved = (
        db.query(Article)
        .filter(Article.story_id == source.id)
        .update({Article.story_id: target.id})
    )
    db.query(Claim).filter(Claim.story_id == source.id).update({Claim.story_id: target.id})
    db.add(
        StoryCorrection(
            action="merge",
            source_story_id=source.id,
            target_story_id=target.id,
            article_ids_json=_json_dumps(source_article_ids),
            correction_data_json=_json_dumps({"moved_articles": moved}),
            note=body.note,
        )
    )
    db.delete(source)
    db.expire(target, ["articles"])
    rebuild_story_embedding(db, target)
    target.updated_at = datetime.datetime.utcnow()
    db.commit()
    return {"moved_articles": moved, "target_story_id": target.id}


@app.post("/api/stories/split")
@app.post("/stories/split")
def split_story(
    body: SplitStoryBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    story = db.query(Story).filter(Story.id == body.story_id).first()
    if not story:
        raise HTTPException(404, "Story not found")
    articles = (
        db.query(Article)
        .filter(Article.id.in_(body.article_ids), Article.story_id == story.id)
        .all()
    )
    if not articles:
        raise HTTPException(400, "No matching articles in story")
    total_articles = db.query(func.count(Article.id)).filter(Article.story_id == story.id).scalar() or 0
    if len(articles) >= total_articles:
        raise HTTPException(400, "A split must leave at least one article in the original story")
    new_story = Story(
        ai_headline=articles[0].original_headline,
        ai_summary=story.ai_summary,
        topic=story.topic,
        cluster_method="admin_split",
        cluster_confidence=1.0,
    )
    db.add(new_story)
    db.flush()
    for article in articles:
        article.story_id = new_story.id
    db.flush()
    db.expire(story, ["articles"])
    db.expire(new_story, ["articles"])
    rebuild_story_embedding(db, story)
    rebuild_story_embedding(db, new_story)
    db.add(
        StoryCorrection(
            action="split",
            source_story_id=story.id,
            target_story_id=new_story.id,
            article_ids_json=json.dumps(body.article_ids),
            note=body.note,
        )
    )
    db.commit()
    db.refresh(new_story)
    return {"new_story_id": new_story.id, "article_ids": body.article_ids}


@app.post("/api/articles/{article_id}/move")
def move_article(
    article_id: int,
    body: MoveArticleBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    article = db.query(Article).filter(Article.id == article_id).first()
    target = db.query(Story).filter(Story.id == body.target_story_id).first()
    if not article:
        raise HTTPException(404, "Article not found")
    if not target:
        raise HTTPException(404, "Target story not found")
    source_id = article.story_id
    if source_id == target.id:
        raise HTTPException(400, "Article already belongs to that story")
    article.story_id = target.id
    db.add(StoryCorrection(
        action="move_article",
        source_story_id=source_id,
        target_story_id=target.id,
        article_ids_json=_json_dumps([article.id]),
        note=body.note,
    ))
    db.flush()
    if source_id:
        source = db.query(Story).filter(Story.id == source_id).first()
        if source:
            db.expire(source, ["articles"])
            rebuild_story_embedding(db, source)
    db.expire(target, ["articles"])
    rebuild_story_embedding(db, target)
    target.updated_at = datetime.datetime.utcnow()
    db.commit()
    return {"article_id": article.id, "source_story_id": source_id, "target_story_id": target.id}


@app.post("/api/recluster")
@app.post("/recluster")
def recluster(
    background_tasks: BackgroundTasks,
    _: None = Depends(require_admin),
):
    """Rebuild every story from stored articles. Runs in the background."""
    if jobs.is_busy():
        raise HTTPException(409, "Another job is running. Try again when it finishes.")
    background_tasks.add_task(jobs.run_recluster_job)
    return {"message": "Re-clustering started in background"}


@app.get("/api/crawl-runs")
@app.get("/crawl-runs")
def crawl_runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    rows = db.query(CrawlRun).order_by(CrawlRun.started_at.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "status": r.status,
            "feeds_attempted": r.feeds_attempted,
            "feeds_succeeded": r.feeds_succeeded,
            "feeds_failed": r.feeds_failed,
            "articles_new": r.articles_new,
            "errors": _json_loads(r.errors_json, []),
        }
        for r in rows
    ]


@app.post("/api/crawl")
@app.post("/crawl")
def trigger_crawl(
    background_tasks: BackgroundTasks,
    _: None = Depends(require_admin),
):
    if jobs.is_busy():
        return {"message": f"A {jobs.job_status()['job']} job is already running", "started": False}
    background_tasks.add_task(jobs.run_crawl_job)
    return {"message": "Crawl started in background", "started": True}


class AutoCrawlBody(BaseModel):
    enabled: Optional[bool] = None
    interval_minutes: Optional[int] = Field(default=None, ge=1, le=1440)


def _auto_crawl_payload(db: Session) -> dict[str, Any]:
    last_run = db.query(CrawlRun).order_by(CrawlRun.started_at.desc()).first()
    return {
        **jobs.read_auto_crawl(db),
        **jobs.job_status(),
        "min_interval_minutes": jobs.MIN_INTERVAL_MINUTES,
        "last_crawl": {
            "started_at": last_run.started_at.isoformat() + "Z" if last_run and last_run.started_at else None,
            "status": last_run.status if last_run else None,
            "articles_new": last_run.articles_new if last_run else None,
        } if last_run else None,
    }


@app.get("/api/auto-crawl")
def get_auto_crawl(db: Session = Depends(get_db), _: None = Depends(require_admin)):
    return _auto_crawl_payload(db)


@app.put("/api/auto-crawl")
def update_auto_crawl(
    body: AutoCrawlBody,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    jobs.write_auto_crawl(db, enabled=body.enabled, interval_minutes=body.interval_minutes)
    return _auto_crawl_payload(db)


@app.post("/api/auto-crawl/tick")
def auto_crawl_tick(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    """Cron-friendly: crawl only if Auto Crawl is on and the interval has elapsed.

    Free hosting sleeps idle web services, so an external scheduler (see
    .github/workflows/auto-crawl.yml) calls this to wake the API and honour
    the Auto Crawl switch set in the Admin panel.
    """
    due, reason, state = jobs.check_auto_crawl_due(db)
    if due:
        background_tasks.add_task(jobs.run_auto_crawl_if_due)
    return {"started": due, "reason": reason, "enabled": state["enabled"], "next_run_at": state["next_run_at"]}


# Backward-compatible list shape: some clients expect a bare array.
# Provide /api/stories/list/raw that always returns items array only — frontend will be updated.
@app.get("/api/stories/raw")
def list_stories_raw(
    topic: Optional[str] = None,
    lang: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    payload = list_stories(
        topic=topic, lang=lang, search=search, skip=skip, limit=limit, min_sources=1, db=db
    )
    return payload["items"]


@app.post("/api/admin/reset-db")
@app.post("/admin/reset-db")
def reset_database(
    db: Session = Depends(get_db),
    _: None = Depends(require_admin),
):
    db.query(StoryCorrection).delete()
    db.query(AnalysisRun).delete()
    db.query(CrawlRun).delete()
    db.query(Claim).delete()
    db.query(Article).delete()
    db.query(Story).delete()
    db.query(Source).delete()
    db.commit()

    ensure_entity_file()
    src_created, src_updated = seed_sources(db)
    pairs_added, _ = seed_eval_pairs(db)
    demo_n = seed_demo_story(db)

    return {
        "ok": True,
        "message": "Database reset and seeded successfully",
        "sources_seeded": src_created or src_updated,
        "eval_pairs": pairs_added,
        "demo_articles": demo_n,
    }

