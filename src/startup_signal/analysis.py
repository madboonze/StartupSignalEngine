"""Baseline sentiment and intent classifier.

A transparent word/phrase rule set, NOT a trained model. It misses sarcasm and
context. Predictions are versioned so a better model can be compared with it.
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import insert_for
from .models import ModelPrediction, Post

MODEL_VERSION = "lexicon-v1"

POSITIVE = {"great", "love", "loved", "excellent", "useful", "helpful", "helped", "saved",
            "fast", "reliable", "impressive", "recommend", "good", "amazing", "solid", "easy"}
NEGATIVE = {"bad", "bug", "broken", "slow", "crash", "crashes", "hate", "expensive", "worse",
            "terrible", "confusing", "frustrating", "disappointed", "cancel", "cancelled", "fails"}
NEGATORS = {"not", "no", "never", "isn't", "wasn't", "don't", "doesn't"}

# First matching rule wins, so the more specific intents come first.
INTENTS = [
    ("switching_intent", r"\b(switch(ed|ing)? (from|to|away)|migrat(ed|ing)|moving (from|to))\b"),
    ("purchase_intent", r"\b(pricing|buy|bought|paid plan|subscri(be|bed|ption)|trial|upgrade)\b"),
    ("feature_request", r"\b(wish|please add|feature request|would be (nice|great) if|needs? support)\b"),
    ("dissatisfaction", r"\b(bug|broken|crash(es)?|cancel(led)?|frustrat\w+|disappointed|fails?)\b"),
    ("comparison", r"\b(vs\.?|versus|compared (to|with)|better than|alternative to)\b"),
    ("developer_interest", r"\b(api|sdk|github|repo|integrat\w+|open[- ]source)\b"),
    ("recommendation", r"\b(recommend\w*|worth trying|you should try)\b"),
    ("adoption", r"\b(we use|i use|using it|rolled out|deployed|adopted)\b"),
]


def classify_sentiment(text: str) -> tuple[str, float]:
    words = re.findall(r"[a-z']+", text.lower())
    positive = negative = 0
    for index, word in enumerate(words):
        polarity = 1 if word in POSITIVE else -1 if word in NEGATIVE else 0
        if NEGATORS & set(words[max(0, index - 2):index]):
            polarity = -polarity
        positive += polarity > 0
        negative += polarity < 0
    if positive and negative:
        return "mixed", 0.4
    hits = positive + negative
    if not hits:
        return "neutral", 0.3
    return ("positive" if positive else "negative"), min(0.5 + 0.1 * hits, 0.8)


def classify_intent(text: str) -> tuple[str, float]:
    for label, pattern in INTENTS:
        if re.search(pattern, text, re.IGNORECASE):
            return label, 0.5
    return "none", 0.3


def analyze_posts(session: Session) -> int:
    """Label posts that have no prediction from this model version."""
    done = select(ModelPrediction.post_id).where(ModelPrediction.model_version == MODEL_VERSION)
    posts = session.execute(select(Post.id, Post.text).where(
        Post.id.not_in(done), Post.source != "gdelt-news")).all()
    rows = []
    for post_id, text in posts:
        for task, classify in (("sentiment", classify_sentiment), ("intent", classify_intent)):
            label, confidence = classify(text)
            rows.append(dict(post_id=post_id, model_version=MODEL_VERSION, task=task,
                             label=label, confidence=confidence))
    if rows:
        session.execute(insert_for(session)(ModelPrediction).on_conflict_do_nothing(), rows)
    return len(posts)
