"""T8: endpoints called in code equal the README's "API endpoints used" list."""
import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load():
    spec = importlib.util.spec_from_file_location("check_endpoints", ROOT / "scripts" / "check_endpoints.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_readme_matches_code():
    assert load().main() == 0


def test_code_matches_client_constants():
    from ohl.client import ENDPOINTS_USED

    assert load().in_code() == set(ENDPOINTS_USED)


def test_missing_endpoint_fails(tmp_path, capsys):
    mod = load()
    shutil.copytree(ROOT / "src", tmp_path / "src")
    text = (ROOT / "README.md").read_text().replace("/v5/real-world-assets/map", "/v5/real-world-assets/other")
    (tmp_path / "README.md").write_text(text)
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    mod.ROOT = tmp_path
    assert mod.main() == 1
    out = capsys.readouterr().out
    assert "missing from README: /v5/real-world-assets/map" in out


def test_endpoint_without_doc_section_fails(tmp_path, capsys):
    mod = load()
    shutil.copytree(ROOT / "src", tmp_path / "src")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    (tmp_path / "docs").mkdir()
    doc = (ROOT / "docs" / "ENDPOINTS.md").read_text().replace("## `GET /v1/exchange/map`", "## exchange map")
    (tmp_path / "docs" / "ENDPOINTS.md").write_text(doc)
    mod.ROOT = tmp_path
    assert mod.main() == 1
    assert "missing from docs/ENDPOINTS.md: /v1/exchange/map" in capsys.readouterr().out
