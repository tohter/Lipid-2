"""Thin adapter from extractor records to the standalone Boxes event schema."""
from __future__ import annotations

from typing import Dict, List, Optional


def adapt_events(sentences) -> List[Dict]:
    """Flatten sentence facts while retaining event order and negation."""
    output = []
    for sentence_index, sentence in enumerate(sentences):
        for event_index, event in enumerate(getattr(sentence, "events", []) or []):
            output.append({
                "subject": str(getattr(event, "subject", "") or ""),
                "action": str(getattr(event, "action", "") or ""),
                "obj": str(getattr(event, "obj", "") or ""),
                "negated": bool(getattr(event, "negated", False)),
                "evidence": str(getattr(event, "evidence", "") or ""),
                "order": (sentence_index, event_index),
            })
    return output


def events_from_text(text: str, extractor: Optional[object] = None) -> List[Dict]:
    """Extract text through the existing parser without changing it."""
    if extractor is None:
        from core.extract import SimpleExtractor
        extractor = SimpleExtractor()
    return adapt_events(extractor.extract_text(text))
