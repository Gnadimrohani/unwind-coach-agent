"""Persistent Vector Store for BBO Curiosity Prompts & Past Breakthroughs.

Combines:
  1. A local persistent cosine-similarity vector index (zero heavy native build
     dependencies; deterministic and fast in CI and local dev).
  2. An optional Google Cloud Vertex AI Search (Discovery Engine) retrieval
     bridge when ``UNWIND_VERTEX_SEARCH_DATASTORE`` is configured in GCP.

Every indexed user breakthrough is scrubbed through ``PIIRedactor`` before
persisting to disk.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from unwind_coach.observability.tracing import traced_span
from unwind_coach.security.pii_redactor import get_pii_redactor

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_VECTOR_DIM = 256


def _embed_text(text: str) -> list[float]:
    """Compute a normalized sparse-projected hashed unigram+bigram embedding."""
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return [0.0] * _VECTOR_DIM

    vec = [0.0] * _VECTOR_DIM
    features: list[str] = list(tokens)
    features.extend(f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1))
    # Character trigrams add resilience to morphological variations (worry/worrying).
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append(f"#{tok[i : i + 3]}#")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest[:2], "big") % _VECTOR_DIM
        sign = 1.0 if (digest[2] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


@dataclass
class VectorDocument:
    """Single searchable coaching document or anonymized user breakthrough."""

    doc_id: str
    title: str
    content: str
    category: str  # e.g. "bbo_curiosity", "rain_script", "mental_noting", "user_breakthrough"
    tags: list[str] = field(default_factory=list)
    user_id: str = "global"
    embedding: list[float] = field(default_factory=list)


DEFAULT_SEED_DOCUMENTS: list[dict[str, Any]] = [
    {
        "doc_id": "bbo-curiosity-body-scan",
        "title": "Interest-Based Somatic Curiosity (BBO)",
        "category": "bbo_curiosity",
        "tags": ["worry", "tightness", "chest", "curiosity", "third_gear", "bbo"],
        "content": (
            "Shift from closed self-criticism ('Why am I anxious again?') to open "
            "curiosity ('Hmm, what does this tightness in my chest or stomach actually "
            "feel like right now — warm, tight, buzzing, or heavy?'). Curiosity feels "
            "physically open and rewarding compared to the contraction of worry."
        ),
    },
    {
        "doc_id": "bbo-rain-acute-wave",
        "title": "RAIN Four-Step Micro-Practice",
        "category": "rain_script",
        "tags": ["panic", "acute", "rain", "tight", "overwhelm", "presentation", "meeting"],
        "content": (
            "R - Recognize what is arising ('This is anxiety / uncertainty'). "
            "A - Allow it to be here without forcing it away. "
            "I - Investigate gently in the body ('Where is the sensation strongest?'). "
            "N - Note the sensation objectively as it shifts ('tightness', 'restlessness', 'thinking')."
        ),
    },
    {
        "doc_id": "bbo-mental-noting-worry",
        "title": "Real-Time Mental Noting for Rumination",
        "category": "mental_noting",
        "tags": ["rumination", "overthinking", "sleep", "night", "thoughts", "noting"],
        "content": (
            "Silently label mental chatter in one or two neutral words — 'thinking', "
            "'planning', 'worrying', 'catastrophizing' — creating space between you "
            "and the habit loop without arguing with the thought."
        ),
    },
    {
        "doc_id": "bbo-doomscrolling-pause",
        "title": "Disenchantment Check for Doomscrolling & Phone Checking",
        "category": "bbo_curiosity",
        "tags": ["doomscrolling", "phone", "scrolling", "night", "procrastination", "restless"],
        "content": (
            "Notice the urge to grab the phone as a trigger. Before or during scrolling, "
            "ask: 'What am I actually getting from this right now?' Register the eye fatigue, "
            "mental scatter, and hollow feeling so the basal ganglia updates its reward value, "
            "then try a Bigger Better Offer like 3 curious slow breaths."
        ),
    },
    {
        "doc_id": "bbo-procrastination-curiosity",
        "title": "Unwinding Procrastination Loops with Curiosity",
        "category": "bbo_curiosity",
        "tags": ["procrastination", "avoidance", "deadline", "work", "stuck"],
        "content": (
            "Procrastination is often an avoidance behavior triggered by unpleasant uncertainty "
            "or fear of imperfection. Map the trigger, feel the subtle dread in the body with "
            "curiosity, and ask: 'What is one tiny 2-minute step I am curious to explore?'"
        ),
    },
    {
        "doc_id": "bbo-self-compassion-reset",
        "title": "Self-Compassion Over Shame Loops (Growth Mindset)",
        "category": "self_compassion",
        "tags": ["shame", "slip", "failed", "guilt", "frustrated", "compassion"],
        "content": (
            "Slipping back into an old worry or stress-eating loop is not a personal failure — "
            "it is simply a data point showing an old basal-ganglia habit running on autopilot. "
            "Treat each moment of noticing as a win for awareness."
        ),
    },
    {
        "doc_id": "bbo-five-finger-breathing",
        "title": "Tactile Curiosity: Five-Finger Breathing",
        "category": "bbo_curiosity",
        "tags": ["breathing", "grounding", "stress_eating", "urge", "somatic", "bbo"],
        "content": (
            "Trace slowly up each finger as you inhale and down each finger as you exhale. "
            "Focus on the physical sensation of touch — giving your brain a grounding, "
            "always-available Bigger Better Offer when an urge spikes."
        ),
    },
]


class CoachingVectorStore:
    """Persistent vector store for BBO knowledge and PII-scrubbed breakthroughs."""

    def __init__(self, index_path: str | Path | None = None) -> None:
        raw_path = index_path or os.getenv(
            "UNWIND_VECTOR_STORE_PATH", "./data/bbo_vector_index.json"
        )
        self._index_path = Path(raw_path)
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        self._redactor = get_pii_redactor()
        self._docs: dict[str, VectorDocument] = {}
        self._vertex_datastore = os.getenv("UNWIND_VERTEX_SEARCH_DATASTORE") or None
        self._load_or_seed()

    def _load_or_seed(self) -> None:
        if self._index_path.exists():
            try:
                raw_items = json.loads(self._index_path.read_text(encoding="utf-8"))
                for item in raw_items:
                    doc = VectorDocument(**item)
                    self._docs[doc.doc_id] = doc
                if self._docs:
                    return
            except Exception:
                # Rebuild cleanly if index file was corrupted.
                self._docs = {}
        self.seed_defaults()

    def seed_defaults(self) -> int:
        """Seed the curated Unwinding Anxiety BBO & RAIN knowledge base."""
        for item in DEFAULT_SEED_DOCUMENTS:
            self.upsert_document(
                doc_id=item["doc_id"],
                title=item["title"],
                content=item["content"],
                category=item["category"],
                tags=item["tags"],
                user_id="global",
                persist=False,
            )
        self._persist()
        return len(DEFAULT_SEED_DOCUMENTS)

    def upsert_document(
        self,
        *,
        doc_id: str,
        title: str,
        content: str,
        category: str,
        tags: list[str] | None = None,
        user_id: str = "global",
        persist: bool = True,
    ) -> VectorDocument:
        """Add or update a PII-scrubbed document in the persistent vector index."""
        clean_title = self._redactor.redact_text(title)
        clean_content = self._redactor.redact_text(content)
        clean_tags = [self._redactor.redact_text(t) for t in (tags or [])]
        searchable = f"{clean_title} {clean_content} {' '.join(clean_tags)} {category}"
        doc = VectorDocument(
            doc_id=doc_id,
            title=clean_title,
            content=clean_content,
            category=category,
            tags=clean_tags,
            user_id=user_id,
            embedding=_embed_text(searchable),
        )
        self._docs[doc_id] = doc
        if persist:
            self._persist()
        return doc

    def search(
        self,
        query: str,
        *,
        user_id: str = "global",
        category: str | None = None,
        top_k: int = 3,
    ) -> list[dict[str, Any]]:
        """Retrieve top-k semantically relevant BBO prompts or past breakthroughs.

        Queries Vertex AI Search first if configured on GCP, otherwise executes
        against the persistent local cosine-similarity vector store.
        """
        with traced_span(
            "vector_store.search",
            attributes={"category": category or "all", "top_k": top_k},
        ):
            if self._vertex_datastore:
                vertex_hits = self._search_vertex_ai(query, top_k=top_k)
                if vertex_hits:
                    return vertex_hits

            query_vec = _embed_text(query)
            scored: list[tuple[float, VectorDocument]] = []
            for doc in self._docs.values():
                if doc.user_id not in ("global", user_id):
                    continue
                if category and doc.category != category:
                    continue
                score = _cosine_similarity(query_vec, doc.embedding)
                scored.append((score, doc))

            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "category": doc.category,
                    "content": doc.content,
                    "tags": doc.tags,
                    "relevance_score": round(score, 4),
                    "scope": doc.user_id,
                }
                for score, doc in scored[:top_k]
            ]

    def delete_user_documents(self, user_id: str) -> int:
        """Delete all user-scoped breakthrough vectors while keeping global library."""
        to_remove = [
            doc_id for doc_id, doc in self._docs.items() if doc.user_id == user_id
        ]
        for doc_id in to_remove:
            del self._docs[doc_id]
        if to_remove:
            self._persist()
        return len(to_remove)

    def _search_vertex_ai(self, query: str, *, top_k: int) -> list[dict[str, Any]]:
        """Optional Vertex AI Search (Discovery Engine) query bridge on GCP."""
        try:
            from google.cloud import discoveryengine_v1 as discoveryengine

            client = discoveryengine.SearchServiceClient()
            request = discoveryengine.SearchRequest(
                serving_config=f"{self._vertex_datastore}/servingConfigs/default_search",
                query=query,
                page_size=top_k,
            )
            results = []
            for hit in client.search(request=request):
                data = dict(hit.document.derived_struct_data)
                results.append(
                    {
                        "doc_id": hit.document.id,
                        "title": str(data.get("title", "Vertex AI Coaching Prompt")),
                        "category": "vertex_ai_search",
                        "content": str(data.get("snippets", data.get("content", ""))),
                        "tags": [],
                        "relevance_score": 1.0,
                        "scope": "global",
                    }
                )
            return results
        except Exception:
            return []

    def _persist(self) -> None:
        serialized = [asdict(doc) for doc in self._docs.values()]
        self._index_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")


@lru_cache(maxsize=1)
def get_vector_store() -> CoachingVectorStore:
    """Return a cached singleton ``CoachingVectorStore``."""
    return CoachingVectorStore()
