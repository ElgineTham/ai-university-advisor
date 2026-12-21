"""UW CS B.S. knowledge base: labeled text chunks stored in a local Chroma database."""

from .errors import (
    EvalError,
    IngestError,
    KnowledgeError,
    LLMError,
    LLMNotConfigured,
    SourceError,
    StoreError,
)

__all__ = [
    "KnowledgeError", "SourceError", "StoreError", "IngestError",
    "LLMNotConfigured", "LLMError", "EvalError",
]
