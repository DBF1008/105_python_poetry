from __future__ import annotations

import json

from typing import TYPE_CHECKING

import pytest

from poetry.repositories.pypi_repository import PyPiRepository


if TYPE_CHECKING:
    from cleo.testers.command_tester import CommandTester

    from poetry.config.source import Source
    from poetry.poetry import Poetry
    from tests.types import CommandTesterFactory


@pytest.fixture
def tester(
    command_tester_factory: CommandTesterFactory,
    poetry_with_source: Poetry,
    add_multiple_sources: None,
) -> CommandTester:
    return command_tester_factory("source show", poetry=poetry_with_source)


@pytest.fixture
def tester_no_sources(
    command_tester_factory: CommandTesterFactory,
    poetry_without_source: Poetry,
) -> CommandTester:
    return command_tester_factory("source show", poetry=poetry_without_source)


@pytest.fixture
def tester_pypi(
    command_tester_factory: CommandTesterFactory,
    poetry_with_pypi: Poetry,
) -> CommandTester:
    return command_tester_factory("source show", poetry=poetry_with_pypi)


@pytest.fixture
def tester_pypi_and_other(
    command_tester_factory: CommandTesterFactory,
    poetry_with_pypi_and_other: Poetry,
) -> CommandTester:
    return command_tester_factory("source show", poetry=poetry_with_pypi_and_other)


@pytest.fixture
def tester_all_types(
    command_tester_factory: CommandTesterFactory,
    poetry_with_source: Poetry,
    add_all_source_types: None,
) -> CommandTester:
    return command_tester_factory("source show", poetry=poetry_with_source)


@pytest.fixture
def tester_supplemental_implicit_pypi(
    command_tester_factory: CommandTesterFactory,
    poetry_with_supplemental_only: Poetry,
) -> CommandTester:
    # PyPI is enabled implicitly because no primary source is configured.
    poetry_with_supplemental_only.pool.add_repository(PyPiRepository())
    return command_tester_factory(
        "source show", poetry=poetry_with_supplemental_only
    )


def test_source_show_simple(tester: CommandTester) -> None:
    tester.execute("")

    expected = """\
name      : existing
url       : https://existing.com
priority  : primary

name      : one
url       : https://one.com
priority  : primary

name      : two
url       : https://two.com
priority  : primary
""".splitlines()
    assert [
        line.strip() for line in tester.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester.status_code == 0


@pytest.mark.parametrize("modifier", ["lower", "upper"])
def test_source_show_one(
    tester: CommandTester, source_one: Source, modifier: str
) -> None:
    tester.execute(getattr(f"{source_one.name}", modifier)())

    expected = """\
name      : one
url       : https://one.com
priority  : primary
""".splitlines()
    assert [
        line.strip() for line in tester.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester.status_code == 0


@pytest.mark.parametrize("modifier", ["lower", "upper"])
def test_source_show_two(
    tester: CommandTester, source_one: Source, source_two: Source, modifier: str
) -> None:
    tester.execute(getattr(f"{source_one.name} {source_two.name}", modifier)())

    expected = """\
name      : one
url       : https://one.com
priority  : primary

name      : two
url       : https://two.com
priority  : primary
""".splitlines()
    assert [
        line.strip() for line in tester.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester.status_code == 0


@pytest.mark.parametrize(
    "source_str",
    (
        "source_primary",
        "source_supplemental",
        "source_explicit",
    ),
)
def test_source_show_given_priority(
    tester_all_types: CommandTester, source_str: str, request: pytest.FixtureRequest
) -> None:
    source = request.getfixturevalue(source_str)
    tester_all_types.execute(f"{source.name}")

    expected = f"""\
name      : {source.name}
url       : {source.url}
priority  : {source.name}
""".splitlines()
    assert [
        line.strip() for line in tester_all_types.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester_all_types.status_code == 0


def test_source_show_pypi(tester_pypi: CommandTester) -> None:
    tester_pypi.execute("")
    expected = """\
name      : PyPI
priority  : primary
""".splitlines()
    assert [
        line.strip() for line in tester_pypi.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester_pypi.status_code == 0


def test_source_show_pypi_and_other(tester_pypi_and_other: CommandTester) -> None:
    tester_pypi_and_other.execute("")
    expected = """\
name      : existing
url       : https://existing.com
priority  : primary

name      : PyPI
priority  : primary
""".splitlines()
    assert [
        line.strip()
        for line in tester_pypi_and_other.io.fetch_output().strip().splitlines()
    ] == expected
    assert tester_pypi_and_other.status_code == 0


def test_source_show_no_sources(tester_no_sources: CommandTester) -> None:
    tester_no_sources.execute("")
    assert (
        tester_no_sources.io.fetch_output().strip()
        == "No sources configured for this project."
    )
    assert tester_no_sources.status_code == 0


def test_source_show_no_sources_missing_name(
    tester_no_sources: CommandTester,
) -> None:
    tester_no_sources.execute("error")
    assert (
        tester_no_sources.io.fetch_error().strip()
        == "No source found with name(s): error"
    )
    assert tester_no_sources.status_code == 1


def test_source_show_no_sources_implicit_pypi(
    tester_no_sources: CommandTester, poetry_without_source: Poetry
) -> None:
    poetry_without_source.pool.add_repository(PyPiRepository())
    tester_no_sources.execute("")

    output = tester_no_sources.io.fetch_output().strip()
    lines = [line.strip() for line in output.splitlines()]

    # Implicit PyPI is now rendered as a priority-ordered entry, while the
    # explanatory notice is still printed so the interactive output does not
    # lose information.
    assert "name      : PyPI" in lines
    assert "priority  : primary" in lines
    assert "PyPI is implicitly enabled as a primary source." in output

    assert tester_no_sources.status_code == 0


def test_source_show_error(tester: CommandTester) -> None:
    tester.execute("error")
    assert tester.io.fetch_error().strip() == "No source found with name(s): error"
    assert tester.status_code == 1


def test_source_show_missing_among_present(tester: CommandTester) -> None:
    # "one" exists but "nonexistent" does not: the missing name must be reported
    # explicitly and no partial output should be emitted.
    tester.execute("one nonexistent")

    assert (
        tester.io.fetch_error().strip()
        == "No source found with name(s): nonexistent"
    )
    assert tester.io.fetch_output().strip() == ""
    assert tester.status_code == 1


def test_source_show_json(tester: CommandTester) -> None:
    tester.execute("--format json")

    assert json.loads(tester.io.fetch_output()) == [
        {"name": "existing", "url": "https://existing.com", "priority": "primary"},
        {"name": "one", "url": "https://one.com", "priority": "primary"},
        {"name": "two", "url": "https://two.com", "priority": "primary"},
    ]
    assert tester.status_code == 0


def test_source_show_json_filtered(tester: CommandTester) -> None:
    tester.execute("one --format json")

    assert json.loads(tester.io.fetch_output()) == [
        {"name": "one", "url": "https://one.com", "priority": "primary"},
    ]
    assert tester.status_code == 0


def test_source_show_json_no_sources(tester_no_sources: CommandTester) -> None:
    tester_no_sources.execute("--format json")

    assert json.loads(tester_no_sources.io.fetch_output()) == []
    assert tester_no_sources.status_code == 0


def test_source_show_json_pypi_implicit(
    tester_no_sources: CommandTester, poetry_without_source: Poetry
) -> None:
    poetry_without_source.pool.add_repository(PyPiRepository())
    tester_no_sources.execute("--format json")

    # The implicit PyPI source appears as a structured entry (no url key) and no
    # prose notice is emitted in JSON mode.
    assert json.loads(tester_no_sources.io.fetch_output()) == [
        {"name": "PyPI", "priority": "primary"},
    ]
    assert tester_no_sources.status_code == 0


def test_source_show_json_implicit_pypi_priority_order(
    tester_supplemental_implicit_pypi: CommandTester,
) -> None:
    tester_supplemental_implicit_pypi.execute("--format json")

    # PyPI (primary) is searched before the supplemental source, so it must come
    # first in the effective-priority ordering.
    assert json.loads(tester_supplemental_implicit_pypi.io.fetch_output()) == [
        {"name": "PyPI", "priority": "primary"},
        {
            "name": "supplemental",
            "url": "https://supplemental.com",
            "priority": "supplemental",
        },
    ]
    assert tester_supplemental_implicit_pypi.status_code == 0


def test_source_show_text_implicit_pypi_priority_order(
    tester_supplemental_implicit_pypi: CommandTester,
) -> None:
    tester_supplemental_implicit_pypi.execute("")

    output = tester_supplemental_implicit_pypi.io.fetch_output()

    # The implicit PyPI entry (primary) is rendered before the supplemental one.
    assert output.index("PyPI") < output.index("supplemental")
    assert tester_supplemental_implicit_pypi.status_code == 0


def test_source_show_invalid_format(tester: CommandTester) -> None:
    tester.execute("--format xml")

    assert "Invalid format" in tester.io.fetch_error()
    assert tester.status_code == 1
