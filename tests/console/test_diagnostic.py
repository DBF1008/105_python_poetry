from __future__ import annotations

import pytest

from cleo.io.buffered_io import BufferedIO

from poetry.console.diagnostic import DiagnosticWriter


@pytest.fixture
def io() -> BufferedIO:
    return BufferedIO()


@pytest.fixture
def diag(io: BufferedIO) -> DiagnosticWriter:
    return DiagnosticWriter(io)


class TestDiagnosticWriterError:
    def test_writes_to_stderr(self, diag: DiagnosticWriter, io: BufferedIO) -> None:
        diag.error("something went wrong")

        assert io.fetch_error() == "\nsomething went wrong\n\n"
        assert io.fetch_output() == ""

    def test_blank_line_padding_before_and_after(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.error("boom")

        error = io.fetch_error()
        lines = error.split("\n")
        # leading blank line, message, trailing blank line, trailing empty split
        assert lines[0] == ""
        assert lines[1] == "boom"
        assert lines[2] == ""

    def test_cleo_tags_are_processed_for_styling(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.error("Invalid version <c1>foo</>")

        # cleo processes tags for styling; the stripped text must be correct
        assert "Invalid version foo" in io.fetch_error()

    def test_preserves_multiline_messages(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.error("line one\nline two")

        assert "line one\nline two" in io.fetch_error()

    def test_multiple_calls_each_get_padding(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.error("first")
        diag.error("second")

        error = io.fetch_error()
        assert error == "\nfirst\n\n\nsecond\n\n"


class TestDiagnosticWriterWarn:
    def test_writes_to_stderr(self, diag: DiagnosticWriter, io: BufferedIO) -> None:
        diag.warn("careful now")

        assert io.fetch_error() == "careful now\n"
        assert io.fetch_output() == ""

    def test_no_blank_line_padding(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.warn("careful now")

        error = io.fetch_error()
        # exactly one line, no extra blank lines
        assert error == "careful now\n"

    def test_cleo_tags_are_processed_for_styling(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.warn("<warning>heads up</>")

        # cleo processes tags for styling; the stripped text must be correct
        assert "heads up" in io.fetch_error()


class TestDiagnosticWriterInfo:
    def test_writes_to_stdout(self, diag: DiagnosticWriter, io: BufferedIO) -> None:
        diag.info("all good")

        assert io.fetch_output() == "all good\n"
        assert io.fetch_error() == ""

    def test_cleo_tags_are_processed_for_styling(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.info("<info>fyi</>")

        # cleo processes tags for styling; the stripped text must be correct
        assert io.fetch_output() == "fyi\n"


class TestDiagnosticWriterFrozen:
    def test_is_frozen_dataclass(self, io: BufferedIO) -> None:
        diag = DiagnosticWriter(io)
        with pytest.raises(AttributeError):
            diag._io = io  # type: ignore[misc]


class TestDiagnosticWriterStreamRouting:
    def test_error_and_info_go_to_different_streams(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.error("bad")
        diag.info("good")

        stderr = io.fetch_error()
        stdout = io.fetch_output()
        assert "bad" in stderr
        assert "bad" not in stdout
        assert "good" in stdout
        assert "good" not in stderr

    def test_warn_and_error_share_stderr(
        self, diag: DiagnosticWriter, io: BufferedIO
    ) -> None:
        diag.warn("warning")
        diag.error("error")

        stderr = io.fetch_error()
        assert "warning" in stderr
        assert "error" in stderr
