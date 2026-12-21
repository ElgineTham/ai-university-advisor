"""AC-8, AC-9 .. AC-12, AC-18 .. AC-20, AC-26, AC-27: source loading and prose chunking."""
import dataclasses

import pytest

from advisor.knowledge import KnowledgeError, SourceError
from advisor.knowledge.chunks import (Chunk, SourceDoc, chunk_document, load_source,
                                      load_sources)
from corpus_helpers import AC9_BODY, front_matter, load_doc, words, write_doc


# ---------------------------------------------------------------- AC-8

def test_ac8_load_source_basic(tmp_path):
    p = write_doc(tmp_path, body="\n\n  Hello body.  \n\n")
    doc = load_source(p)
    assert isinstance(doc, SourceDoc)
    assert doc.doc_id == "admissions-faq"
    assert doc.title == "Admissions FAQ"
    assert doc.source == "https://example.edu/adm"
    assert str(doc.retrieved) == "2026-12-01"
    assert doc.degrees == ("all", "cs")
    assert doc.body == "Hello body."
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.title = "x"


@pytest.mark.parametrize("order", [
    ["degrees", "retrieved", "source", "title"],
    ["source", "title", "degrees", "retrieved"],
])
def test_ac8_any_key_order(tmp_path, order):
    p = write_doc(tmp_path, order=order, body=AC9_BODY)
    doc = load_source(p)
    assert (doc.title, doc.source, doc.degrees) == (
        "Admissions FAQ", "https://example.edu/adm", ("all", "cs"))
    assert doc.body == AC9_BODY


def test_ac8_values_stripped_and_degrees_deduped(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("---\ntitle:   Spaced Title  \nsource:  https://example.edu/a \n"
                 "retrieved: 2026-01-02 \ndegrees:  cs ,all, cs , all\n---\nBody\n",
                 encoding="utf-8")
    doc = load_source(p)
    assert doc.title == "Spaced Title"
    assert doc.source == "https://example.edu/a"
    assert doc.degrees == ("all", "cs")


def test_ac8_body_with_later_rule_lines_kept(tmp_path):
    body = "First.\n\n---\n\nSecond."
    doc = load_source(write_doc(tmp_path, body=body))
    assert doc.body == body


# ---------------------------------------------------------------- AC-18

BAD_CASES = {
    "no_front_matter": "Just a body\nwith text.\n",
    "unclosed": "---\ntitle: T\nsource: https://e.edu/a\nretrieved: 2026-01-01\ndegrees: cs\nBody\n",
    "unknown_key": front_matter(extra=[("author", "me")]),
    "empty_title": front_matter(title=""),
    "empty_source": front_matter(source=""),
    "empty_retrieved": front_matter(retrieved=""),
    "empty_degrees": front_matter(degrees=""),
    "http_source": front_matter(source="http://example.edu"),
    "bad_month": front_matter(retrieved="2026-13-01"),
    "no_dashes_date": front_matter(retrieved="20261201"),
    "iso_week_date": front_matter(retrieved="2026-W01-1"),
    "not_a_date": front_matter(retrieved="yesterday"),
    "bad_degree": front_matter(degrees="cs, bio"),
    "empty_body": front_matter(body=""),
    "whitespace_body": front_matter(body="   \n\n  "),
    "missing_title": front_matter(omit=["title"]),
    "missing_source": front_matter(omit=["source"]),
    "missing_retrieved": front_matter(omit=["retrieved"]),
    "missing_degrees": front_matter(omit=["degrees"]),
}


@pytest.mark.parametrize("case", sorted(BAD_CASES))
def test_ac18_bad_front_matter(tmp_path, case):
    p = tmp_path / "doc-one.md"
    p.write_text(BAD_CASES[case], encoding="utf-8")
    with pytest.raises(SourceError) as ei:
        load_source(p)
    assert "doc-one.md" in str(ei.value)
    assert isinstance(ei.value, KnowledgeError)


def test_ac18_invalid_doc_id_file_name(tmp_path):
    p = write_doc(tmp_path, name="Bad Name.md")
    with pytest.raises(SourceError) as ei:
        load_source(p)
    assert "Bad Name.md" in str(ei.value)


@pytest.mark.parametrize("name", ["Upper.md", "under_score.md", "-lead.md", "trail-.md"])
def test_ac18_other_invalid_doc_ids(tmp_path, name):
    p = write_doc(tmp_path, name=name)
    with pytest.raises(SourceError):
        load_source(p)


def test_ac18_valid_date_edges(tmp_path):
    assert str(load_source(write_doc(tmp_path, retrieved="2024-02-29")).retrieved) == "2024-02-29"
    with pytest.raises(SourceError):
        load_source(write_doc(tmp_path / "b", retrieved="2025-02-29"))


# ---------------------------------------------------------------- AC-19

def test_ac19_missing_dir(tmp_path):
    with pytest.raises(SourceError):
        load_sources(tmp_path / "nope")


def test_ac19_empty_dir(tmp_path):
    assert load_sources(tmp_path) == []


def test_ac19_ignores_other_files_and_subdirs_sorted(tmp_path):
    write_doc(tmp_path, name="zeta.md")
    write_doc(tmp_path, name="alpha.md")
    write_doc(tmp_path, name="mid-2.md")
    (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")
    sub = tmp_path / "sub"
    write_doc(sub, name="nested.md")
    (tmp_path / "dir.md").mkdir()  # a directory named like a doc is not a file
    docs = load_sources(tmp_path)
    assert [d.doc_id for d in docs] == ["alpha", "mid-2", "zeta"]
    assert all(isinstance(d, SourceDoc) for d in docs)


# ---------------------------------------------------------------- AC-9

def test_ac9_sections_and_ids(tmp_path):
    doc = load_doc(tmp_path, AC9_BODY, title="T")
    chunks = chunk_document(doc)
    assert [c.id for c in chunks] == ["admissions-faq-001", "admissions-faq-002",
                                      "admissions-faq-003"]
    assert [c.text for c in chunks] == [
        "T\n\nIntro para.",
        "T > How to apply\n\nStep one.\n\nStep two.",
        "T > Deadlines\n\nFeb 15.",
    ]
    assert [c.title for c in chunks] == ["T", "T > How to apply", "T > Deadlines"]
    assert all(isinstance(c, Chunk) for c in chunks)


def test_ac9_paragraph_internal_newlines_kept(tmp_path):
    doc = load_doc(tmp_path, "line a\nline b\n\n\n\nnext para")
    (c,) = chunk_document(doc)
    assert c.text == "T\n\nline a\nline b\n\nnext para"


def test_ac9_heading_stripped_of_hashes_and_spaces(tmp_path):
    doc = load_doc(tmp_path, "###   Deep Heading\nText.")
    (c,) = chunk_document(doc)
    assert c.title == "T > Deep Heading"
    assert c.text == "T > Deep Heading\n\nText."


# ---------------------------------------------------------------- AC-10 / AC-27 packing

def two_para(a, b):
    return words("a", 1, a) + "\n\n" + words("b", 1, b)


def test_ac10_exactly_max_words_is_one_chunk(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, two_para(25, 25)), max_words=50, overlap_words=0)
    assert len(chunks) == 1
    assert chunks[0].text == "T\n\n" + two_para(25, 25)


def test_ac10_one_over_max_words_is_two_chunks(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, two_para(25, 26)), max_words=50, overlap_words=0)
    assert len(chunks) == 2
    assert chunks[0].text == "T\n\n" + words("a", 1, 25)
    assert chunks[1].text == "T\n\n" + words("b", 1, 26)


def test_ac10_one_under_max_words_is_one_chunk(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, two_para(25, 24)), max_words=50, overlap_words=0)
    assert len(chunks) == 1


def test_ac10_prefix_does_not_count_toward_max(tmp_path):
    body = "# A very long heading with many many many words in it\n" + two_para(25, 25)
    (c,) = chunk_document(load_doc(tmp_path, body, title="Long title here too"),
                          max_words=50, overlap_words=0)
    assert c.text.startswith("Long title here too > A very long heading")


def test_ac10_chunks_never_cross_sections(tmp_path):
    body = "short one\n\n# H\nshort two"
    chunks = chunk_document(load_doc(tmp_path, body), max_words=50, overlap_words=0)
    assert [c.text for c in chunks] == ["T\n\nshort one", "T > H\n\nshort two"]


def test_ac10_packing_flushes_and_restarts(tmp_path):
    body = "\n\n".join([words("a", 1, 30), words("b", 1, 30), words("c", 1, 15)])
    chunks = chunk_document(load_doc(tmp_path, body), max_words=50, overlap_words=0)
    assert [c.text for c in chunks] == [
        "T\n\n" + words("a", 1, 30),
        "T\n\n" + words("b", 1, 30) + "\n\n" + words("c", 1, 15),
    ]


# ---------------------------------------------------------------- AC-11 windows

def test_ac11_windows_with_overlap(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 120)),
                            max_words=50, overlap_words=10)
    assert [c.text for c in chunks] == [
        "T\n\n" + words("w", 1, 50),
        "T\n\n" + words("w", 41, 90),
        "T\n\n" + words("w", 81, 120),
    ]


def test_ac11_windows_zero_overlap(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 100)),
                            max_words=50, overlap_words=0)
    assert [c.text for c in chunks] == ["T\n\n" + words("w", 1, 50),
                                        "T\n\n" + words("w", 51, 100)]


def test_ac11_long_paragraph_flushes_current_chunk_first(tmp_path):
    body = "tiny start\n\n" + words("w", 1, 70)
    chunks = chunk_document(load_doc(tmp_path, body), max_words=50, overlap_words=0)
    assert [c.text for c in chunks] == ["T\n\ntiny start",
                                        "T\n\n" + words("w", 1, 50),
                                        "T\n\n" + words("w", 51, 70)]


def test_ac11_window_ids_sequential(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 120)),
                            max_words=50, overlap_words=10)
    assert [c.id for c in chunks] == ["admissions-faq-001", "admissions-faq-002",
                                      "admissions-faq-003"]


def test_ac11_default_parameters_are_300_and_50(tmp_path):
    # 700 words: step 250 -> windows start 0, 250, 500 (500..700 reaches last word)
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 700)))
    assert [c.text for c in chunks] == ["T\n\n" + words("w", 1, 300),
                                        "T\n\n" + words("w", 251, 550),
                                        "T\n\n" + words("w", 501, 700)]


# ---------------------------------------------------------------- AC-12

def test_ac12_ids_across_sections_and_fields(tmp_path):
    body = "intro\n\n# S1\n" + words("p", 1, 80) + "\n\n# S2\nlast"
    doc = load_doc(tmp_path, body, degrees="cs, all")
    chunks = chunk_document(doc, max_words=50, overlap_words=0)
    assert [c.id for c in chunks] == [f"admissions-faq-{i:03d}" for i in range(1, 5)]
    assert len({c.id for c in chunks}) == 4
    for c in chunks:
        assert c.source == "https://example.edu/adm"
        assert c.degrees == ("all", "cs")
        assert c.type == "prose"
        assert c.course_id is None


def test_ac12_deterministic(tmp_path):
    doc = load_doc(tmp_path, AC9_BODY)
    assert chunk_document(doc) == chunk_document(doc)


# ---------------------------------------------------------------- AC-20

@pytest.mark.parametrize("bad", [49, 0, -1, 50.0, True])
def test_ac20_bad_max_words(tmp_path, bad):
    doc = load_doc(tmp_path, "text")
    with pytest.raises(ValueError):
        chunk_document(doc, max_words=bad)


@pytest.mark.parametrize("bad", [-1, 50, 51, True, 5.0])
def test_ac20_bad_overlap_words(tmp_path, bad):
    doc = load_doc(tmp_path, "text")
    with pytest.raises(ValueError):
        chunk_document(doc, max_words=50, overlap_words=bad)


@pytest.mark.parametrize("max_words,overlap", [(50, 0), (50, 49), (51, 50), (300, 50)])
def test_ac20_accepted(tmp_path, max_words, overlap):
    doc = load_doc(tmp_path, "text")
    out = chunk_document(doc, max_words=max_words, overlap_words=overlap)
    assert [c.text for c in out] == ["T\n\ntext"]


def test_ac20_overlap_49_windows(tmp_path):
    # step 1: windows start 0.. until a window reaches the last word (word 51 -> start 1)
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 51)),
                            max_words=50, overlap_words=49)
    assert [c.text for c in chunks] == ["T\n\n" + words("w", 1, 50),
                                        "T\n\n" + words("w", 2, 51)]


# ---------------------------------------------------------------- AC-26

def test_ac26_headings_only_gives_empty(tmp_path):
    assert chunk_document(load_doc(tmp_path, "# One\n\n## Two\n### Three")) == []


def test_ac26_empty_sections_dropped_and_numbering(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, "# A\n\n# B\ntext"))
    assert [(c.id, c.title) for c in chunks] == [("admissions-faq-001", "T > B")]


def test_ac26_no_headings_all_titled_doc_title(tmp_path):
    body = words("w", 1, 120)
    chunks = chunk_document(load_doc(tmp_path, body, title="Plain Doc"),
                            max_words=50, overlap_words=10)
    assert len(chunks) == 3
    assert {c.title for c in chunks} == {"Plain Doc"}


def test_ac26_unicode_through_chunking(tmp_path):
    (c,) = chunk_document(load_doc(tmp_path, "Café — naïve résumé"))
    assert c.text == "T\n\nCafé — naïve résumé"


# ---------------------------------------------------------------- AC-27

def test_ac27_section_total_exactly_max_one_chunk(tmp_path):
    body = words("a", 1, 10) + "\n\n" + words("b", 1, 40)
    assert len(chunk_document(load_doc(tmp_path, body), max_words=50, overlap_words=0)) == 1


def test_ac27_single_paragraph_exactly_max_not_windowed(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 50)),
                            max_words=50, overlap_words=10)
    assert [c.text for c in chunks] == ["T\n\n" + words("w", 1, 50)]


def test_ac27_paragraph_max_plus_one_zero_overlap(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 51)),
                            max_words=50, overlap_words=0)
    assert [c.text for c in chunks] == ["T\n\n" + words("w", 1, 50), "T\n\nw51"]


def test_ac27_paragraph_one_under_max_not_windowed(tmp_path):
    chunks = chunk_document(load_doc(tmp_path, words("w", 1, 49)),
                            max_words=50, overlap_words=0)
    assert len(chunks) == 1
