import os
from unittest.mock import patch

import pytest

from config import start


@pytest.fixture
def setup_dir(tmp_path, monkeypatch):
    (tmp_path / ".env.example").write_bytes((start.ROOT / ".env.example").read_bytes())
    monkeypatch.setattr(start, "ROOT", tmp_path)
    monkeypatch.setattr(start.sys.stdin, "isatty", lambda: True)
    with patch.dict(os.environ, {}, clear=True):
        yield tmp_path


def test_first_run_keeps_keys_in_process(setup_dir):
    with patch("getpass.getpass", side_effect=["chat-test", "search-test"]):
        start.configure()
    assert os.environ["LLM_API_KEY"] == "chat-test"
    assert os.environ["SEARCH_API_KEY"] == "search-test"
    assert not (setup_dir / ".env").exists()


def test_reuse_and_override_without_editing_file(setup_dir):
    path = setup_dir / ".env"
    original = "LLM_API_KEY=existing\nSEARCH_API_KEY=old\nLLM_FALLBACK_API_KEY=your_gemini_api_key\n"
    path.write_text(original)
    with patch("getpass.getpass", side_effect=["", "new"]):
        start.configure()
    assert os.environ["LLM_API_KEY"] == "existing"
    assert os.environ["SEARCH_API_KEY"] == "new"
    assert not os.environ["LLM_FALLBACK_API_KEY"]
    assert path.read_text() == original


def test_example_key_cannot_start_hosted_chat(setup_dir, monkeypatch):
    (setup_dir / ".env").write_bytes((setup_dir / ".env.example").read_bytes())
    monkeypatch.setattr(start.sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit, match="Missing LLM_API_KEY"):
        start.configure()


def test_missing_defaults_show_setup_hint(setup_dir):
    (setup_dir / ".env.example").unlink()
    with pytest.raises(SystemExit, match=r"\.env\.example"):
        start.configure()


@pytest.mark.parametrize("name,url", [
    ("EMBED_BASE_URL", "notaurl"),
    ("LLM_BASE_URL", "https://localhost:bad/v1"),
])
def test_invalid_provider_stops_before_key_prompt(setup_dir, name, url):
    os.environ[name] = url
    with patch("getpass.getpass") as prompt, pytest.raises(SystemExit, match=name):
        start.configure()
    prompt.assert_not_called()


def test_hosted_embeddings_use_separate_key(setup_dir):
    os.environ["EMBED_BASE_URL"] = "https://example.org/v1"
    with patch("getpass.getpass", side_effect=["chat-test", "", "embed-test"]):
        start.configure()
    assert os.environ["EMBED_API_KEY"] == "embed-test"
    assert not os.environ["SEARCH_API_KEY"]


def test_windows_setup_with_spaces(tmp_path, monkeypatch):
    venv = tmp_path / "Student Portal" / ".venv"
    python = venv / "Scripts" / "python.exe"
    monkeypatch.setattr(start, "VENV", venv)
    monkeypatch.setattr(start, "PYTHON", python)

    def create_venv(command, check):
        assert command == [start.sys.executable, "-m", "venv", venv]
        assert check
        python.parent.mkdir(parents=True)
        python.touch()

    with patch.object(start, "os") as system, patch("subprocess.run", create_venv):
        system.name = "nt"
        with patch("subprocess.call", return_value=1) as launch, pytest.raises(SystemExit) as result:
            start.setup_python()
    launch.assert_called_once_with([str(python), "-X", "utf8", start.__file__])
    assert result.value.code == 1


def test_missing_requirements_install_in_project_venv(monkeypatch):
    monkeypatch.setattr(start.sys, "prefix", str(start.VENV))
    with patch("importlib.util.find_spec", return_value=None), patch("subprocess.run") as install:
        start.setup_python()
    install.assert_called_once_with(
        [start.sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True
    )
