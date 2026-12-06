"""Token counting with the embedding model's own tokenizer.

Chunk sizes are measured in tokens because the embedding model's limits and costs are
in tokens, not characters. Using the model's exact tokenizer (not an approximation such as
tiktoken) means "a 500-token chunk" is exactly what the embedding model receives.
"""

from functools import lru_cache
from importlib.resources import files

from tokenizers import Tokenizer

_TOKENIZER_FILE = "nomic-embed-text-v1.5.tokenizer.json"


@lru_cache
def load_tokenizer() -> Tokenizer:
    """Loads the bundled tokenizer once per process (parsing the 700 KB vocab takes ~50 ms).

    Truncation and padding are switched off explicitly: either would silently change token
    counts (truncation would cut long pages short), and the chunker needs every token.
    """
    tokenizer = Tokenizer.from_str(
        files("ingestion_worker.resources").joinpath(_TOKENIZER_FILE).read_text(encoding="utf-8")
    )
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


def count_tokens(text: str) -> int:
    """Number of tokens the embedding model sees for ``text``, without [CLS]/[SEP] markers."""
    return len(load_tokenizer().encode(text, add_special_tokens=False).ids)
