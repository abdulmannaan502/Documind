"""Unit tests for the recursive chunker. Pure in-memory TextBlocks — no files, no DB."""
import pytest

from app.ingestion.chunking.chunker import RecursiveChunker
from app.ingestion.parsers.base import TextBlock


def test_short_text_produces_a_single_chunk():
    chunker = RecursiveChunker(chunk_size=1000, chunk_overlap=100)
    blocks = [TextBlock(page_number=1, text="A short paragraph that fits in one chunk.")]

    chunks = chunker.chunk_blocks(blocks)

    assert len(chunks) == 1
    assert chunks[0].text == "A short paragraph that fits in one chunk."
    assert chunks[0].chunk_index == 0
    assert chunks[0].page_number == 1


def test_long_text_is_split_into_multiple_chunks_without_exceeding_size():
    chunker = RecursiveChunker(chunk_size=100, chunk_overlap=20)
    paragraph = " ".join(f"word{i}" for i in range(200))  # long, single "paragraph"
    blocks = [TextBlock(page_number=1, text=paragraph)]

    chunks = chunker.chunk_blocks(blocks)

    assert len(chunks) > 1
    assert all(len(c.text) <= 100 for c in chunks)


def test_never_splits_a_word_across_chunks():
    chunker = RecursiveChunker(chunk_size=50, chunk_overlap=10)
    paragraph = " ".join(f"distinctword{i}" for i in range(40))
    blocks = [TextBlock(page_number=1, text=paragraph)]

    chunks = chunker.chunk_blocks(blocks)

    all_words = set(paragraph.split())
    for chunk in chunks:
        for token in chunk.text.split():
            assert token in all_words, f"chunk produced a mangled/partial word: {token!r}"


def test_chunk_indices_are_sequential_starting_at_zero():
    chunker = RecursiveChunker(chunk_size=60, chunk_overlap=10)
    paragraph = " ".join(f"word{i}" for i in range(100))
    blocks = [TextBlock(page_number=1, text=paragraph)]

    chunks = chunker.chunk_blocks(blocks)

    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_page_and_section_boundaries_are_never_merged_into_one_chunk():
    chunker = RecursiveChunker(chunk_size=1000, chunk_overlap=50)
    blocks = [
        TextBlock(page_number=1, text="Short page one text.", section="Intro"),
        TextBlock(page_number=1, text="More text, different section.", section="Details"),
        TextBlock(page_number=2, text="Page two text entirely.", section="Details"),
    ]

    chunks = chunker.chunk_blocks(blocks)

    # Even though every piece individually fits well within chunk_size,
    # a page or section change is always a hard boundary.
    keys = [(c.page_number, c.section) for c in chunks]
    assert keys == [(1, "Intro"), (1, "Details"), (2, "Details")]


def test_consecutive_chunks_overlap():
    chunker = RecursiveChunker(chunk_size=80, chunk_overlap=30)
    paragraph = " ".join(f"tok{i}" for i in range(60))
    blocks = [TextBlock(page_number=1, text=paragraph)]

    chunks = chunker.chunk_blocks(blocks)
    assert len(chunks) >= 2

    first_words = chunks[0].text.split()
    second_words = chunks[1].text.split()
    assert set(first_words) & set(second_words), "expected some overlap between consecutive chunks"


def test_tiny_trailing_piece_is_merged_not_left_standalone():
    chunker = RecursiveChunker(chunk_size=200, chunk_overlap=20, min_chunk_chars=40)
    text = ("First paragraph, long enough to be its own chunk on its own merits here. " * 2) + "\n\ntiny."
    blocks = [TextBlock(page_number=1, text=text)]

    chunks = chunker.chunk_blocks(blocks)

    assert not any(len(c.text) < 10 for c in chunks)


def test_empty_blocks_produce_no_chunks():
    chunker = RecursiveChunker(chunk_size=500, chunk_overlap=50)
    blocks = [TextBlock(page_number=1, text=""), TextBlock(page_number=2, text="   ")]

    assert chunker.chunk_blocks(blocks) == []


@pytest.mark.parametrize("chunk_overlap", [-1, 100])
def test_invalid_overlap_rejected(chunk_overlap):
    with pytest.raises(ValueError):
        RecursiveChunker(chunk_size=100, chunk_overlap=chunk_overlap)


def test_invalid_chunk_size_rejected():
    with pytest.raises(ValueError):
        RecursiveChunker(chunk_size=0, chunk_overlap=0)
