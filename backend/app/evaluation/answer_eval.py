"""Citation and grounding evaluation for /ask answers.

Three distinct levels of confidence, deliberately not conflated:

  * STRUCTURAL — provably true by construction/inspection (e.g. "every
    cited id was actually supplied to the model"). No uncertainty.
  * HEURISTIC  — a cheap proxy that correlates with quality but is not
    proof (e.g. "sentences without a citation marker" as a stand-in for
    "unsupported claims" — a sentence can be trivially true, or a lead-in
    like "Based on the documents:", and still have no marker).
  * SEMANTIC   — would require actually understanding the text (e.g. "is
    this claim really supported by that chunk's content?"). Not
    implemented here — would need an LLM-as-judge, which this module
    deliberately does not add (no OpenAI dependency, no new AI
    capability this phase — see Phase 7 report). CitationEvaluationResult
    below only ever makes STRUCTURAL and HEURISTIC claims.
"""
import re
from dataclasses import dataclass

from app.generation.context import GenerationContext

_CITATION_MARKER = re.compile(r"\[(\d+)\]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class CitationEvaluationResult:
    # STRUCTURAL
    valid: bool  # True iff every cited id was actually supplied
    invalid_citation_ids: set[str]  # cited by the answer but NOT in the supplied context — should always be empty
    supplied_citation_ids: set[str]  # every id the model was given the option to cite
    used_citation_ids: set[str]  # ids the answer actually cited
    unused_citation_ids: set[str]  # supplied but never cited — "context utilization"

    # HEURISTIC
    has_citations: bool
    citation_coverage: float  # used / supplied, in [0, 1] — 0 if nothing was supplied
    unsupported_sentence_count: int  # sentences with no citation marker (heuristic only, see module docstring)
    total_sentence_count: int


def extract_citation_ids(answer_text: str) -> set[str]:
    return set(_CITATION_MARKER.findall(answer_text))


def validate_citations(answer_text: str, context: GenerationContext) -> CitationEvaluationResult:
    """STRUCTURAL + HEURISTIC citation/grounding checks for one answer.

    Citation *integrity* (that ContextEntry metadata corresponds to a
    real retrieved chunk) is guaranteed by construction in
    app.generation.context.ContextBuilder — it builds entries directly
    from RetrievalResults, never from anything the model produces — so
    there is nothing to re-check here beyond confirming the ids line up,
    which `valid`/`invalid_citation_ids` already does.
    """
    supplied = {entry.citation_id for entry in context.entries}
    used = extract_citation_ids(answer_text)
    invalid = used - supplied
    unused = supplied - used

    sentences = [s for s in _SENTENCE_SPLIT.split(answer_text.strip()) if s.strip()]
    unsupported = sum(1 for s in sentences if not _CITATION_MARKER.search(s))

    return CitationEvaluationResult(
        valid=len(invalid) == 0,
        invalid_citation_ids=invalid,
        supplied_citation_ids=supplied,
        used_citation_ids=used,
        unused_citation_ids=unused,
        has_citations=bool(used),
        citation_coverage=(len(used) / len(supplied)) if supplied else 0.0,
        unsupported_sentence_count=unsupported,
        total_sentence_count=len(sentences),
    )
