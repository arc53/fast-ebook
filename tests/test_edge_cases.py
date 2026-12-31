"""Tests for graceful handling of malformed EPUBs."""

from pathlib import Path

import pytest
from fast_ebook import epub

FIXTURES = Path(__file__).parent / "fixtures"


def test_missing_metadata_parses():
    """EPUB with no <metadata> should still parse (empty metadata)."""
    book = epub.read_epub(str(FIXTURES / "missing_metadata.epub"))
    assert book.get_metadata("DC", "title") == []
    assert len(book.get_items()) >= 1  # chapter is still there


def test_empty_manifest_parses():
    """EPUB with empty <manifest/> should parse with zero items."""
    book = epub.read_epub(str(FIXTURES / "empty_manifest.epub"))
    assert len(book.get_items()) == 0
    assert book.get_metadata("DC", "title")[0][0] == "Empty Manifest"


def test_wrong_mimetype_parses():
    """EPUB with wrong mimetype should still parse (lenient)."""
    book = epub.read_epub(str(FIXTURES / "wrong_mimetype.epub"))
    assert book.get_metadata("DC", "title")[0][0] == "Wrong Mimetype"
    assert len(book.get_items()) >= 1


def test_no_spine_parses():
    """EPUB missing <spine> should parse with empty spine."""
    book = epub.read_epub(str(FIXTURES / "no_spine.epub"))
    assert book.get_metadata("DC", "title")[0][0] == "No Spine"
    assert len(book.get_spine()) == 0
    assert len(book.get_items()) >= 1


def test_missing_container_raises():
    """EPUB without META-INF/container.xml should raise."""
    import zipfile, tempfile
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as f:
        with zipfile.ZipFile(f, "w") as zf:
            info = zipfile.ZipInfo("mimetype")
            info.compress_type = zipfile.ZIP_STORED
            zf.writestr(info, "application/epub+zip")
        path = f.name

    with pytest.raises(ValueError, match="container"):
        epub.read_epub(path)

    import os
    os.unlink(path)


def test_non_zip_file_raises(tmp_path):
    """A non-ZIP file should raise a clear error."""
    bad = tmp_path / "bad.epub"
    bad.write_text("this is not a zip")
    with pytest.raises(ValueError):
        epub.read_epub(str(bad))


def _write_epub(path, href, entry, nav_href=None, nav_entry=None):
    """Write a one-chapter EPUB whose manifest says ``href`` and whose ZIP entry is ``entry``."""
    import zipfile

    nav_item = nav = ""
    if nav_href:
        nav_item = (
            f'<item id="nav" href="{nav_href}" media-type="application/xhtml+xml" properties="nav"/>'
        )
        nav = (
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
            f'<nav epub:type="toc"><ol><li><a href="{href}">Chapter</a></li></ol></nav></body></html>'
        )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>",
        )
        zf.writestr(
            "EPUB/content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier>id</dc:identifier>'
            "<dc:title>Book</dc:title><dc:language>en</dc:language></metadata><manifest>"
            f'<item id="ch" href="{href}" media-type="application/xhtml+xml"/>{nav_item}'
            '</manifest><spine><itemref idref="ch"/></spine></package>',
        )
        zf.writestr(f"EPUB/{entry}", "<html><body><p>Chapter text.</p></body></html>")
        if nav_href:
            zf.writestr(f"EPUB/{nav_entry}", nav)
    return str(path)


@pytest.mark.parametrize("lazy", [False, True])
@pytest.mark.parametrize(
    "href, entry",
    [
        ("chapter%20one.xhtml", "chapter one.xhtml"),
        ("caf%C3%A9.xhtml", "café.xhtml"),
        ("part%20one/ch%231.xhtml", "part one/ch#1.xhtml"),
        # Not encoded in the manifest, although it should be.
        ("chapter one.xhtml", "chapter one.xhtml"),
        # The entry name itself holds the escape, or a stray percent sign.
        ("chapter%20one.xhtml", "chapter%20one.xhtml"),
        ("100%.xhtml", "100%.xhtml"),
    ],
)
def test_percent_encoded_href_finds_its_entry(tmp_path, href, entry, lazy):
    """A manifest href is a URL, so its escapes are decoded to find the ZIP entry."""
    path = _write_epub(tmp_path / "book.epub", href, entry)
    book = epub.read_epub(path, options={"lazy": True}) if lazy else epub.read_epub(path)

    item = book.get_item_with_id("ch")
    assert b"Chapter text." in item.get_content()
    assert item.get_name() == href
    assert "Chapter text." in book.to_markdown()


def test_percent_encoded_nav_href_keeps_the_toc(tmp_path):
    """The table of contents is found through an encoded href too."""
    path = _write_epub(tmp_path / "book.epub", "ch.xhtml", "ch.xhtml", "my%20nav.xhtml", "my nav.xhtml")

    assert len(epub.read_epub(path).toc) == 1


def test_percent_encoded_href_survives_roundtrip(tmp_path):
    """A chapter behind an encoded href is still there after write and re-read."""
    path = _write_epub(tmp_path / "book.epub", "chapter%20one.xhtml", "chapter one.xhtml")
    out = str(tmp_path / "out.epub")
    epub.write_epub(out, epub.read_epub(path))

    assert "Chapter text." in epub.read_epub(out).to_markdown()
