from __future__ import annotations

from typing import TYPE_CHECKING
from typing import ClassVar

from cleo.helpers import argument
from cleo.helpers import option

from poetry.console.commands.command import Command


if TYPE_CHECKING:
    from cleo.io.inputs.argument import Argument
    from cleo.io.inputs.option import Option
    from cleo.ui.table import Rows

    from poetry.config.source import Source


class SourceShowCommand(Command):
    name = "source show"
    description = "Show information about sources configured for the project."

    arguments: ClassVar[list[Argument]] = [
        argument(
            "source",
            "Source(s) to show information for. Defaults to showing all sources.",
            optional=True,
            multiple=True,
        ),
    ]

    options: ClassVar[list[Option]] = [
        option(
            "plain",
            None,
            "Output plain text without styles, sorted by effective priority."
            " Includes implicit PyPI. Suitable for CI and diff comparison.",
        ),
    ]

    def notify_implicit_pypi(self) -> None:
        if not self.poetry.pool.has_repository("pypi"):
            return

        self.line(
            "<c1><b>PyPI</> is implicitly enabled as a <b>primary</> source. "
            "If you wish to disable it, or alter its priority please refer to "
            "<b>https://python-poetry.org/docs/repositories/#package-sources</>.</>"
        )
        self.line("")

    def _effective_sources(self) -> list[tuple[Source, bool]]:
        """
        Return all effective sources in final priority order.

        Each entry is ``(source, is_implicit_pypi)``.  The list mirrors the
        order in which the resolver pool would consult the sources: sorted by
        ``Priority`` (PRIMARY → SUPPLEMENTAL → EXPLICIT), with insertion order
        preserved among sources that share the same priority.  When PyPI is
        active implicitly it is appended as a PRIMARY source *after* every
        explicit source — matching ``Factory.create_pool`` semantics.
        """
        from poetry.config.source import Source as SourceCls
        from poetry.repositories.repository_pool import Priority

        sources = self.poetry.get_sources()
        has_explicit_pypi = any(s.name.lower() == "pypi" for s in sources)

        effective: list[tuple[Source, bool]] = [(s, False) for s in sources]

        if not has_explicit_pypi and self.poetry.pool.has_repository("pypi"):
            implicit_pypi = SourceCls(name="PyPI", priority=Priority.PRIMARY)
            effective.append((implicit_pypi, True))

        # Stable sort by Priority value (PRIMARY=1 < SUPPLEMENTAL=2 < EXPLICIT=3).
        # Because Python's sort is stable, insertion order is preserved within
        # each priority tier — exactly how RepositoryPool resolves ties.
        effective.sort(key=lambda item: item[0].priority)

        return effective

    def _show_plain(
        self, effective: list[tuple[Source, bool]], names: list[str]
    ) -> int:
        """Emit a stable, style-free summary suitable for CI diff comparison."""
        if not effective:
            self.line("No sources configured for this project.")
            return 0

        if names:
            lower_names = [name.lower() for name in names]
            source_names_lower = {s.name.lower() for s, _ in effective}

            missing = [n for n, low in zip(names, lower_names)
                       if low not in source_names_lower]
            if missing:
                for name in missing:
                    self.line_error(
                        f"Source '{name}' not found.",
                        style="error",
                    )
                return 1

            display = [
                (s, implicit)
                for s, implicit in effective
                if s.name.lower() in lower_names
            ]
        else:
            display = effective

        for i, (source, is_implicit) in enumerate(display):
            if i > 0:
                self.line("")
            self.line(f"name      : {source.name}")
            if source.url:
                self.line(f"url       : {source.url}")
            self.line(f"priority  : {source.priority.name.lower()}")
            if is_implicit:
                self.line("implicit  : yes")

        return 0

    def handle(self) -> int:
        sources = self.poetry.get_sources()
        names: list[str] = self.argument("source")

        if self.option("plain"):
            effective = self._effective_sources()
            return self._show_plain(effective, names)

        # ── Existing interactive behaviour (unchanged) ──────────────────
        lower_names = [name.lower() for name in names]

        if not sources:
            self.line("No sources configured for this project.\n")
            self.notify_implicit_pypi()
            return 0

        if names and not any(s.name.lower() in lower_names for s in sources):
            self.line_error(
                f"No source found with name(s): {', '.join(names)}",
                style="error",
            )
            return 1

        is_pypi_implicit = True

        for source in sources:
            if names and source.name.lower() not in lower_names:
                continue

            if source.name.lower() == "pypi":
                is_pypi_implicit = False

            table = self.table(style="compact")
            rows: Rows = [["<info>name</>", f" : <c1>{source.name}</>"]]
            if source.url:
                rows.append(["<info>url</>", f" : {source.url}"])
            rows.append(["<info>priority</>", f" : {source.priority.name.lower()}"])
            table.add_rows(rows)
            table.render()
            self.line("")

        if not names and is_pypi_implicit:
            self.notify_implicit_pypi()

        return 0
