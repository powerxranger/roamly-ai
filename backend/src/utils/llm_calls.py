"""LLM call accounting for the graph's operator.add reducer."""


def count_llm_calls(count: int = 1) -> int:
    """Return an LLM call increment. The graph sums these per run."""
    return count
