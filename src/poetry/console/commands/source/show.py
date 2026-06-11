from __future__ import annotations

import json

from enum import Enum
from typing import TYPE_CHECKING
from typing import ClassVar

from cleo.helpers import argument
from cleo.helpers import option

from poetry.config.source import Source
from poetry.console.commands.command import Command
from poetry.repositories.repository_pool import Priority


if TYPE_CHECKING:
    from cleo.io.inputs.argument import Argument
    from cleo.io.inputs.option import Option
    from cleo.ui.table import Rows


class OutputFormats(str, Enum):
    JSON = "json"
    TEXT = "text"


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
            "format",
            None,
            "Format of the output: text or json.",
            flag=False,
            default=OutputFormats.TEXT,
        ),
    ]

    def notify_implicit_pypi(self) -> None:
        self.line(
            "<c1><b>PyPI</> is implicitly enabled as a <b>primary</> source. "
            "If you wish to disable it, or alter its priority please refer to "
            "<b>https://python-poetry.org/docs/repositories/#package-sources</>.</>"
        )
        self.line("")

    def _resolve_sources(self) -> tuple[list[Source], bool]:
        """
        Return the configured sources together with the implicit PyPI source (if
        any), ordered by the priority in which they are actually searched.

        The second element of the tuple indicates whether PyPI is enabled
        implicitly (i.e. it is present in the pool but not declared in
        ``pyproject.toml``).
        """
        sources = list(self.poetry.get_sources())
        has_explicit_pypi = any(s.name.lower() == "pypi" for s in sources)
        implicit_pypi = not has_explicit_pypi and self.poetry.pool.has_repository(
            "pypi"
        )

        if implicit_pypi:
            sources.append(Source(name="PyPI", priority=Priority.PRIMARY))

        # A stable sort keeps the declaration order within the same priority,
        # while ordering the groups (primary, supplemental, explicit) the way
        # they are searched.
        sources.sort(key=lambda s: s.priority)
        return sources, implicit_pypi

    def handle(self) -> int:
        fmt = self.option("format")
        if fmt not in set(OutputFormats):
            self.line_error(
                f"Invalid format \"{fmt}\". "
                f"Expected one of: {', '.join(f.value for f in OutputFormats)}.",
                style="error",
            )
            return 1

        sources, implicit_pypi = self._resolve_sources()

        names = self.argument("source")
        lower_names = [name.lower() for name in names]

        if names:
            available = {source.name.lower() for source in sources}
            missing = [name for name in names if name.lower() not in available]
            if missing:
                self.line_error(
                    f"No source found with name(s): {', '.join(missing)}",
                    style="error",
                )
                return 1

            sources = [
                source for source in sources if source.name.lower() in lower_names
            ]
            show_implicit_notice = implicit_pypi and "pypi" in {
                source.name.lower() for source in sources
            }
        else:
            show_implicit_notice = implicit_pypi

        if fmt == OutputFormats.JSON:
            self.line(json.dumps([source.to_dict() for source in sources], indent=2))
            return 0

        if not sources:
            self.line("No sources configured for this project.\n")
            return 0

        for source in sources:
            table = self.table(style="compact")
            rows: Rows = [["<info>name</>", f" : <c1>{source.name}</>"]]
            if source.url:
                rows.append(["<info>url</>", f" : {source.url}"])
            rows.append(["<info>priority</>", f" : {source.priority.name.lower()}"])
            table.add_rows(rows)
            table.render()
            self.line("")

        if show_implicit_notice:
            self.notify_implicit_pypi()

        return 0
