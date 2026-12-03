import pytest

from voice_agent.textclean import StreamCleaner, strip_think


def run(chunks: list[str]) -> tuple[str, list[str]]:
    c = StreamCleaner()
    out = "".join(c.feed(x) for x in chunks) + c.flush()
    return out, c.delivered


def test_half_typed_delivered_marker_is_dropped_on_flush() -> None:
    assert run(["Done. [delivered:j-7f"]) == ("Done. ", [])
    assert run(["Done. [deliv"]) == ("Done. [deliv", [])  # not yet a marker: spoken as-is


def test_strip_think_whole_string() -> None:
    assert strip_think("<think>plan\nmore</think>Hello.") == "Hello."
    assert strip_think("Hi <think>never closed") == "Hi "


def test_think_block_split_across_chunks() -> None:
    out, _ = run(["<th", "ink>reason", "ing</thi", "nk>\n\nHello ", "there."])
    assert out.strip() == "Hello there."


def test_marker_removed_and_reported_even_when_split() -> None:
    out, ids = run(["Scout is done. ", "[deliv", "ered:j-7f", "3a]"])
    assert out == "Scout is done. "
    assert ids == ["j-7f3a"]


def test_plain_brackets_and_angle_text_survive() -> None:
    out, ids = run(["a [note] and 1 < 2 and [deliv"])
    assert out == "a [note] and 1 < 2 and [deliv"
    assert ids == []


@pytest.mark.parametrize("text", ["No markers here.", "Short"])
def test_text_without_markers_is_unchanged(text: str) -> None:
    assert run([text[:3], text[3:]])[0] == text
