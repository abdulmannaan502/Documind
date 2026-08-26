"""Unit tests for each DocumentParser implementation, against small fixtures."""
import pytest

from app.ingestion.parsers.docx_parser import DOCXParser
from app.ingestion.parsers.factory import get_parser
from app.ingestion.parsers.markdown_parser import MarkdownParser
from app.ingestion.parsers.pdf_parser import PDFParser
from app.ingestion.parsers.text_parser import TextParser
from tests.conftest import FIXTURES_DIR


def _read(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


class TestPDFParser:
    def test_produces_one_block_per_page(self):
        parsed = PDFParser().parse(_read("test.pdf"))
        assert len(parsed.blocks) == 2

    def test_preserves_page_numbers_and_text(self):
        parsed = PDFParser().parse(_read("test.pdf"))
        assert parsed.blocks[0].page_number == 1
        assert "page one" in parsed.blocks[0].text.lower()
        assert parsed.blocks[1].page_number == 2
        assert "page two" in parsed.blocks[1].text.lower()

    def test_page_with_no_text_is_recorded_not_dropped(self):
        import fitz

        pdf = fitz.open()
        pdf.new_page()  # blank page, no text
        content = pdf.tobytes()
        pdf.close()

        parsed = PDFParser().parse(content)
        assert len(parsed.blocks) == 1
        assert parsed.blocks[0].page_number == 1
        assert parsed.blocks[0].text == ""


class TestDOCXParser:
    def test_extracts_paragraphs(self):
        parsed = DOCXParser().parse(_read("test.docx"))
        assert len(parsed.blocks) >= 4

    def test_all_blocks_use_single_logical_page(self):
        parsed = DOCXParser().parse(_read("test.docx"))
        assert all(block.page_number == 1 for block in parsed.blocks)

    def test_headings_become_section_metadata(self):
        parsed = DOCXParser().parse(_read("test.docx"))
        sections = {block.section for block in parsed.blocks}
        assert "Introduction" in sections
        assert "Leave Policy" in sections
        assert "Expense Policy" in sections
        # Heading text itself isn't duplicated as a content block.
        assert not any(block.text == "Leave Policy" for block in parsed.blocks)


class TestTextParser:
    def test_splits_on_blank_lines_into_paragraphs(self):
        # fixture: a title line + 3 body paragraphs, each separated by a blank line.
        parsed = TextParser().parse(_read("test.txt"))
        assert len(parsed.blocks) == 4

    def test_single_logical_page_no_section(self):
        parsed = TextParser().parse(_read("test.txt"))
        assert all(block.page_number == 1 and block.section is None for block in parsed.blocks)


class TestMarkdownParser:
    def test_headings_become_sections(self):
        parsed = MarkdownParser().parse(_read("test.md"))
        sections = {block.section for block in parsed.blocks}
        assert sections == {"Company Policy", "Leave Policy", "Expense Policy"}

    def test_leave_policy_section_contains_expected_text(self):
        parsed = MarkdownParser().parse(_read("test.md"))
        leave_blocks = [b for b in parsed.blocks if b.section == "Leave Policy"]
        assert any("twenty days" in b.text for b in leave_blocks)


class TestParserFactory:
    def test_selects_parser_by_extension(self):
        assert isinstance(get_parser("pdf"), PDFParser)
        assert isinstance(get_parser("docx"), DOCXParser)
        assert isinstance(get_parser("txt"), TextParser)
        assert isinstance(get_parser("md"), MarkdownParser)
        assert isinstance(get_parser(".PDF"), PDFParser)

    def test_unsupported_extension_raises(self):
        from app.ingestion.exceptions import UnsupportedFileTypeError

        with pytest.raises(UnsupportedFileTypeError):
            get_parser("exe")
