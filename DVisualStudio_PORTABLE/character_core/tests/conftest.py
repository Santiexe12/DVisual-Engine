import pytest

from character_core.api import CharacterCore
from character_core.backend.discovery import check_mpfb, find_runtime
from character_core.config import load_config


@pytest.fixture(scope="session")
def backend():
    config = load_config()
    if find_runtime(config)["status"] != "ok" or check_mpfb()["status"] != "ok":
        pytest.skip("Backend real no instalado (Blender/bpy + character-core setup)")
    return config


@pytest.fixture()
def core(tmp_path):
    config = load_config()
    config["project"]["output_root"] = str(tmp_path / "projects")
    return CharacterCore(config)
