from __future__ import annotations

import dataclasses

from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from cleo.io.io import IO


@dataclasses.dataclass(frozen=True)
class DiagnosticWriter:
    """Unified entry point for consistent diagnostic output.

    Centralises conventions for error / warning / info display formatting,
    including tag usage, blank-line padding, and stream routing.  All
    diagnostic paths (config display, source show, python install, etc.)
    should route their output through this writer so that formatting stays
    consistent in one place.
    """

    _io: IO

    # -- public API ----------------------------------------------------------

    def error(self, message: str) -> None:
        """Write an error message to stderr with consistent blank-line padding.

        Convention: a leading blank line, the message, and a trailing blank
        line.  This matches the padding that ``Application._run()`` adds
        around a raised ``PoetryRuntimeError``, so inline errors written via
        this method look identical to errors surfaced through the exception
        path.
        """
        self._io.write_error_line("")
        self._io.write_error_line(message)
        self._io.write_error_line("")

    def warn(self, message: str) -> None:
        """Write a warning message to stderr.

        Unlike :meth:`error`, no extra blank-line padding is added so that
        callers can emit sequences of related warnings without excessive
        vertical whitespace.
        """
        self._io.write_error_line(message)

    def info(self, message: str) -> None:
        """Write an informational message to stdout."""
        self._io.write_line(message)
