from __future__ import annotations

from typing import TYPE_CHECKING

import pytest


if TYPE_CHECKING:
    from cleo.testers.application_tester import ApplicationTester

    from poetry.utils.env import MockEnv


@pytest.fixture(autouse=True)
def patches(mocker, env):  # type: ignore[no-untyped-def]
    mocker.patch("poetry.utils.env.EnvManager.get", return_value=env)


# global directory option written in every supported form
DIR_FORMS = [
    "-C .",
    "--directory .",
    "--directory=.",
    "-P .",
    "--project .",
    "--project=.",
    "-C.",
    "-P.",
]


@pytest.mark.parametrize("g", DIR_FORMS)
@pytest.mark.parametrize("where", ["before", "after"])
def test_probe_dir_option_with_subcommand_opts(
    g: str, where: str, app_tester: ApplicationTester, env: MockEnv
) -> None:
    if where == "before":
        cmd = f"{g} run python -V"
    else:
        cmd = f"run {g} python -V"
    app_tester.execute(cmd, decorated=True)
    assert env.executed == [["python", "-V"]], (cmd, env.executed)


@pytest.mark.parametrize(
    "cmd",
    [
        "run -nC . python -V",
        "run -qC . python -V",
        "run -nP. python -V",
        "run -nP . python -V",
        "-nC . run python -V",
        "run -C . pytest -v -k x",
        "run --directory=. pytest -v -k x",
        "run -P. python -h",
        "run -C . python -m pytest -v",
    ],
)
def test_probe_combined_and_subopts(
    cmd: str, app_tester: ApplicationTester, env: MockEnv
) -> None:
    app_tester.execute(cmd, decorated=True)
    # the subcommand and ALL its args must survive intact
    assert env.executed, (cmd, "nothing executed")
    executed = env.executed[0]
    assert executed[0] in {"python", "pytest"}, (cmd, env.executed)
    # the trailing subcommand option must not have been eaten
    assert executed[-1] in {"-V", "x", "-h", "-v"}, (cmd, env.executed)
