from __future__ import annotations

import json
import os
import re

from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

import pytest

from deepdiff.diff import DeepDiff

from poetry.config.config import Config
from poetry.config.config import PackageFilterPolicy
from poetry.config.config import boolean_normalizer
from poetry.config.config import int_normalizer
from poetry.config.config import str_list_normalizer
from poetry.utils.password_manager import PasswordManager
from tests.helpers import flatten_dict
from tests.helpers import isolated_environment


if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Iterator

    from tests.conftest import DummyBackend

    Normalizer = Callable[[str], Any]


def get_options_based_on_normalizer(normalizer: Normalizer) -> Iterator[str]:
    flattened_config = flatten_dict(obj=Config.default_config, delimiter=".")

    for k in flattened_config:
        if Config._get_normalizer(k) == normalizer:
            yield k


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("foo, bar ,  baz", ["foo", "bar", "baz"]),
        (", ,", []),
        ("", []),
    ],
)
def test_str_list_normalizer(value: str, expected: list[str]) -> None:
    assert str_list_normalizer(value) == expected


def test_package_filter_policy_normalizes_and_matches_packages() -> None:
    policy = PackageFilterPolicy("PyTest,black")

    assert policy.packages == frozenset({"black", "pytest"})
    assert policy.allows("Poetry")
    assert not policy.allows("PyTest")
    assert policy.has_exact_package("PyTest")
    assert not policy.has_exact_package("Poetry")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("installer.parallel", True),
        ("virtualenvs.create", True),
        ("requests.max-retries", 0),
        ("solver.min-release-age", 0),
        ("solver.min-release-age-exclude", None),
        ("solver.min-release-age-exclude-source", None),
    ],
)
def test_config_get_default_value(
    config: Config, name: str, value: bool | int | None
) -> None:
    assert config.get(name) is value


def test_config_get_processes_depended_on_values(
    config: Config, config_cache_dir: Path
) -> None:
    assert str(config_cache_dir / "virtualenvs") == config.get("virtualenvs.path")


def test_config_process_resolves_falsy_values(config: Config) -> None:
    """Falsy config values (False, 0) must not be treated as missing
    during string interpolation."""
    assert config.process("{requests.max-retries}") == "0"


def generate_environment_variable_tests() -> Iterator[tuple[str, str, str, bool]]:
    data: list[tuple[Normalizer, list[tuple[str, Any]]]] = [
        (
            boolean_normalizer,
            [
                ("true", True),
                ("false", False),
                ("True", True),
                ("False", False),
                ("1", True),
                ("0", False),
            ],
        ),
        (int_normalizer, [("4", 4), ("2", 2)]),
    ]

    for normalizer, values in data:
        for env_value, value in values:
            for name in get_options_based_on_normalizer(normalizer=normalizer):
                env_var = "POETRY_" + re.sub("[.-]+", "_", name).upper()
                yield name, env_var, env_value, value


@pytest.mark.parametrize(
    ("name", "env_var", "env_value", "value"),
    list(generate_environment_variable_tests()),
)
def test_config_get_from_environment_variable(
    config: Config,
    environ: Iterator[None],
    name: str,
    env_var: str,
    env_value: str,
    value: bool,
) -> None:
    os.environ[env_var] = env_value
    assert config.get(name) is value


def test_config_get_from_environment_variable_nested(
    config: Config,
    environ: Iterator[None],
) -> None:
    options = config.default_config["virtualenvs"]["options"]
    expected = {}

    for k, v in options.items():
        if isinstance(v, bool):
            expected[k] = not v
            os.environ[f"POETRY_VIRTUALENVS_OPTIONS_{k.upper().replace('-', '_')}"] = (
                "true" if expected[k] else "false"
            )

    assert config.get("virtualenvs.options") == expected


@pytest.mark.parametrize(
    ("path_config", "expected"),
    [("~/.venvs", Path.home() / ".venvs"), ("venv", Path("venv"))],
)
def test_config_expands_tilde_for_virtualenvs_path(
    config: Config, path_config: str, expected: Path
) -> None:
    config.merge({"virtualenvs": {"path": path_config}})
    assert config.virtualenvs_path == expected


def test_disabled_keyring_is_unavailable(
    config: Config, with_simple_keyring: None, dummy_keyring: DummyBackend
) -> None:
    manager = PasswordManager(config)
    assert manager.use_keyring

    config.config["keyring"]["enabled"] = False
    manager = PasswordManager(config)
    assert not manager.use_keyring


@pytest.mark.parametrize(
    ("value", "invalid"),
    [
        # non-serialised json
        ("BAD=VALUE", True),
        # good value
        (json.dumps({"CC": "gcc", "--build-option": ["--one", "--two"]}), False),
        # non-string key
        ('{0: "hello"}', True),
        # non-string value in list
        ('{"world": ["hello", 0]}', True),
    ],
)
def test_config_get_from_environment_variable_build_config_settings(
    value: str,
    invalid: bool,
    config: Config,
) -> None:
    with isolated_environment(
        {
            "POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_DEMO": value,
        },
        clear=True,
    ):
        configured_value = config.get("installer.build-config-settings.demo")

        if invalid:
            assert configured_value is None
        else:
            assert not DeepDiff(configured_value, json.loads(value))


def test_build_config_settings_env_override_does_not_leak_after_clear(
    config: Config,
) -> None:
    """An env override for installer.build-config-settings must be a per-read
    overlay: it is never written back into ``self._config``, so once the
    environment variable is gone the package-level setting is gone too.

    Guards against re-introducing an in-place ``self._config[...].update(env)``
    which would make stale build args bleed into the next read/install.
    """
    before = config.get("installer.build-config-settings")
    # snapshot (deepcopy) so a leak that mutates self._config can't sneak past
    # an identity comparison against the very dict we are watching.
    raw_before = deepcopy(config.raw()["installer"]["build-config-settings"])

    with isolated_environment(
        {
            "POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_FOO": (
                '{"--build-option": "--verbose"}'
            )
        },
        clear=False,
    ):
        with_env = config.get("installer.build-config-settings")
        assert with_env.get("foo") == {"--build-option": "--verbose"}
        # the override must not have been persisted into the backing config
        assert config.raw()["installer"]["build-config-settings"] == raw_before

    after = config.get("installer.build-config-settings")
    assert after == before
    assert "foo" not in after
    assert config.raw()["installer"]["build-config-settings"] == raw_before


def test_build_config_settings_env_merges_with_file_config(
    config: Config,
) -> None:
    """File-configured and env-provided settings merge for a read; clearing the
    environment leaves the file config intact and drops only the env package."""
    config.merge(
        {
            "installer": {
                "build-config-settings": {"file-pkg": {"--global-option": "--quiet"}}
            }
        }
    )
    file_only = {"file-pkg": {"--global-option": "--quiet"}}
    assert config.get("installer.build-config-settings") == file_only

    with isolated_environment(
        {
            "POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_ENV_PKG": (
                '{"--build-option": "--verbose"}'
            )
        },
        clear=False,
    ):
        assert config.get("installer.build-config-settings") == {
            "file-pkg": {"--global-option": "--quiet"},
            "env-pkg": {"--build-option": "--verbose"},
        }

    # env-pkg disappears with the variable; file-pkg survives untouched.
    assert config.get("installer.build-config-settings") == file_only


def test_build_config_settings_distinct_packages_do_not_pollute_each_other(
    config: Config,
) -> None:
    """Reading settings for one package then another in the same process (same
    Config instance) must not let the first package's env override bleed into the
    second read."""
    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_PKG_A": '{"a": "1"}'},
        clear=False,
    ):
        assert config.get("installer.build-config-settings") == {"pkg-a": {"a": "1"}}

    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_PKG_B": '{"b": "2"}'},
        clear=False,
    ):
        got = config.get("installer.build-config-settings")
        assert got == {"pkg-b": {"b": "2"}}
        assert "pkg-a" not in got


def test_build_config_settings_returned_value_is_isolated_from_config(
    config: Config,
) -> None:
    """The dict returned by ``get`` must not share mutable references with
    ``self._config`` / ``Config.default_config``: mutating it must not write
    back into the configuration."""
    config.merge(
        {"installer": {"build-config-settings": {"pkg": {"--opt": "v"}}}}
    )

    returned = config.get("installer.build-config-settings")
    returned["pkg"]["--opt"] = "MUTATED"
    returned["injected"] = {"x": "y"}

    fresh = config.get("installer.build-config-settings")
    assert fresh == {"pkg": {"--opt": "v"}}
    assert "injected" not in fresh
    # the shared class-level default must never accumulate package settings
    assert Config.default_config["installer"]["build-config-settings"] == {}
