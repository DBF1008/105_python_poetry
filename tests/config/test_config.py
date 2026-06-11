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


# Save a reference to the real Config.create *before* the autouse test
# fixture replaces it with mocker.patch.  This lets the regression tests
# below exercise the production code path directly.
_real_config_create = Config.create.__func__  # type: ignore[attr-defined]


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


# ---------------------------------------------------------------------------
# Regression: Config state isolation
#
# Verify that consecutive Config instances and Config.create() calls do NOT
# leak build-config-settings (or any merged overrides) between each other.
# ---------------------------------------------------------------------------


def test_config_instances_are_isolated_from_env_var_overrides() -> None:
    """Env-var build-config-settings must not persist on a fresh Config
    instance created after the env vars are cleared."""
    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_PKG_A": '{"--opt": "val"}'},
        clear=True,
    ):
        c1 = Config()
        assert c1.get("installer.build-config-settings.pkg-a") == {"--opt": "val"}

    # Env vars are cleared.  A new Config must NOT see the old settings.
    c2 = Config()
    assert c2.get("installer.build-config-settings.pkg-a") is None
    assert c2.get("installer.build-config-settings") == {}


def test_config_instances_are_isolated_from_merge_overrides() -> None:
    """Merging build-config-settings into one Config instance must NOT leak
    into a subsequently created instance."""
    c1 = Config()
    c1.merge(
        {
            "installer": {
                "build-config-settings": {"pkg-a": {"--opt": "val"}},
            }
        }
    )
    assert c1.get("installer.build-config-settings.pkg-a") == {"--opt": "val"}

    # A fresh instance must start clean.
    c2 = Config()
    assert c2.get("installer.build-config-settings.pkg-a") is None
    assert c2.get("installer.build-config-settings") == {}


def test_consecutive_config_reads_do_not_cross_pollute_packages() -> None:
    """Reading build-config-settings for package A with env vars, then
    reading for package B after clearing env vars, must NOT carry A's
    settings into B's result."""
    # Round 1 – env override for pkg-a
    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_PKG_A": '{"CC": "gcc"}'},
        clear=True,
    ):
        c1 = Config()
        pkg_a_settings = c1.get("installer.build-config-settings.pkg-a")
        assert pkg_a_settings == {"CC": "gcc"}

    # Round 2 – env override for pkg-b (pkg-a env var is gone)
    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_PKG_B": '{"CC": "clang"}'},
        clear=True,
    ):
        c2 = Config()
        assert c2.get("installer.build-config-settings.pkg-b") == {"CC": "clang"}
        assert c2.get("installer.build-config-settings.pkg-a") is None

    # Round 3 – no env vars at all
    c3 = Config()
    assert c3.get("installer.build-config-settings") == {}


def test_env_override_does_not_mutate_underlying_config() -> None:
    """Reading build-config-settings with an env override must NOT bake the
    override into the Config instance's raw data."""
    with isolated_environment(
        {"POETRY_INSTALLER_BUILD_CONFIG_SETTINGS_DEMO": '{"flag": "on"}'},
        clear=True,
    ):
        c = Config()
        # The overlay is visible through get()…
        assert c.get("installer.build-config-settings.demo") == {"flag": "on"}
        # …but the raw config dict is NOT mutated.
        assert "demo" not in c.raw().get("installer", {}).get(
            "build-config-settings", {}
        )

    # After clearing the env var, the overlay disappears completely.
    assert c.get("installer.build-config-settings.demo") is None


def test_config_create_returns_independent_instances(
    mocker: Any, tmp_path: Path
) -> None:
    """Config.create() must return a new instance on every call so that
    mutations on one instance cannot leak to the next caller."""
    import poetry.config.config as config_module

    # Reset the module-level cache so we start from a known state.
    config_module._global_config_cache = None  # type: ignore[attr-defined]
    config_module._global_config_source = None  # type: ignore[attr-defined]
    config_module._global_auth_config_source = None  # type: ignore[attr-defined]

    # Point CONFIG_DIR at an empty temp dir so no real user config is loaded.
    mocker.patch.object(config_module, "CONFIG_DIR", tmp_path)

    c1 = _real_config_create(Config)
    c2 = _real_config_create(Config)

    # They must be distinct instances.
    assert c1 is not c2

    # Mutating one must not affect the other or future calls.
    c1.merge(
        {
            "installer": {
                "build-config-settings": {"leaked-pkg": {"flag": "old"}},
            }
        }
    )
    assert c1.get("installer.build-config-settings.leaked-pkg") == {"flag": "old"}

    c3 = _real_config_create(Config)
    assert c3.get("installer.build-config-settings.leaked-pkg") is None
    assert c2.get("installer.build-config-settings.leaked-pkg") is None


def test_config_create_env_and_file_merge_isolation(
    mocker: Any, tmp_path: Path
) -> None:
    """Simulate the factory.py pattern: Config.create() followed by merge()
    with local project config.  A subsequent Config.create() must NOT see
    the previous project's build-config-settings."""
    import poetry.config.config as config_module

    config_module._global_config_cache = None  # type: ignore[attr-defined]
    config_module._global_config_source = None  # type: ignore[attr-defined]
    config_module._global_auth_config_source = None  # type: ignore[attr-defined]

    mocker.patch.object(config_module, "CONFIG_DIR", tmp_path)

    # --- Project A: merges pkg-a build settings into its config copy ---
    config_a = _real_config_create(Config)
    config_a.merge(
        {
            "installer": {
                "build-config-settings": {"pkg-a": {"CC": "gcc"}},
            }
        }
    )
    assert config_a.get("installer.build-config-settings.pkg-a") == {"CC": "gcc"}

    # --- Project B: must start clean, no trace of pkg-a ---
    config_b = _real_config_create(Config)
    assert config_b.get("installer.build-config-settings.pkg-a") is None
    assert config_b.get("installer.build-config-settings") == {}

    # Project B adds its own settings.
    config_b.merge(
        {
            "installer": {
                "build-config-settings": {"pkg-b": {"CC": "clang"}},
            }
        }
    )
    assert config_b.get("installer.build-config-settings.pkg-b") == {"CC": "clang"}
    # Project A is unaffected by B's merge.
    assert config_a.get("installer.build-config-settings.pkg-b") is None
