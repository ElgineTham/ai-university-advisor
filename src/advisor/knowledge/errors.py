"""Error types for the knowledge base."""


class KnowledgeError(Exception):
    """Base class for knowledge-base errors."""


class SourceError(KnowledgeError):
    """A bad source document or descriptions file."""


class StoreError(KnowledgeError):
    """A store problem, such as an embedder mismatch."""


class IngestError(KnowledgeError):
    """An ingest-level problem, such as a duplicate chunk id."""


class LLMNotConfigured(KnowledgeError):
    """No API key and no injected client."""


class LLMError(KnowledgeError):
    """The LLM call failed."""


class EvalError(KnowledgeError):
    """A bad answer-key file."""
