#!/usr/bin/env python3
"""Start the portal with credentials for this session."""

import getpass
import importlib.util
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import warnings
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def setup_python():
    if Path(sys.prefix) != VENV:
        if not VENV.exists():
            python = sys.executable if os.name == "nt" else shutil.which("python3.12") or sys.executable
            print("Creating .venv...", flush=True)
            subprocess.run([python, "-m", "venv", VENV], check=True)
        if not PYTHON.is_file():
            raise SystemExit("Incomplete .venv. Move it aside and run this script again.")
        script = str(Path(__file__).resolve())
        if os.name == "nt":
            # Keep the terminal open and let subprocess quote Windows paths.
            raise SystemExit(subprocess.call([str(PYTHON), "-X", "utf8", script]))
        os.execv(PYTHON, [str(PYTHON), script])
    if sys.version_info < (3, 11):
        raise SystemExit("Use Python 3.11 or newer for .venv.")
    modules = ("fastapi", "uvicorn", "openai", "chromadb", "trafilatura", "yaml", "httpx", "dotenv")
    if any(importlib.util.find_spec(name) is None for name in modules):
        print("Installing project requirements...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True)


def prompt_key(name, label, required=False):
    key = os.getenv(name, "").strip()
    if key.startswith("your_"):
        key = ""
    if sys.stdin.isatty():
        hint = "Enter to reuse" if key else "required" if required else "Enter to skip"
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass(f"{label} {name} (hidden, {hint}): ").strip() or key
    if required and not key:
        raise SystemExit(f"Missing {name}. Run this script in a terminal to enter it.")
    os.environ[name] = key


def provider_host(name):
    try:
        url = urlsplit(os.environ[name])
        if url.scheme in ("http", "https") and url.hostname and url.port != 0:
            return url.hostname
    except ValueError:
        pass
    raise SystemExit(f"Check {name} in .env.")


def configure():
    from dotenv import dotenv_values, load_dotenv

    load_dotenv(ROOT / ".env")
    defaults = dotenv_values(ROOT / ".env.example")
    for name in ("LLM_BASE_URL", "LLM_MODEL", "EMBED_BASE_URL", "EMBED_MODEL"):
        if not os.getenv(name):
            if not defaults.get(name):
                raise SystemExit(f"Restore .env.example or set {name} in .env.")
            os.environ[name] = defaults[name]
    chat = provider_host("LLM_BASE_URL")
    embed = provider_host("EMBED_BASE_URL")
    local = {"localhost", "127.0.0.1", "::1"}
    print(f"Chat provider: {chat}  Model: {os.environ['LLM_MODEL']}", flush=True)
    prompt_key("LLM_API_KEY", "Chat", required=chat not in local)
    prompt_key("SEARCH_API_KEY", "Serper")
    if os.getenv("LLM_FALLBACK_API_KEY", "").startswith("your_"):
        os.environ["LLM_FALLBACK_API_KEY"] = ""
    if embed not in local:
        prompt_key("EMBED_API_KEY", f"Embeddings ({embed})", required=True)
    elif not os.getenv("EMBED_API_KEY"):
        os.environ["EMBED_API_KEY"] = defaults.get("EMBED_API_KEY") or "ollama"
    if not os.getenv("SEARCH_API_KEY"):
        print("Live search is off.")


def main():
    os.chdir(ROOT)
    setup_python()
    configure()
    if not Path("index/chroma.sqlite3").is_file():
        print("No local index yet. See README for optional indexing.")
    import uvicorn

    sys.path.insert(0, str(ROOT))
    with socket.socket() as sock:
        for port in range(8000, 8010):
            try:
                sock.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            raise SystemExit("No free local port from 8000 to 8009.")
        print(f"Open http://127.0.0.1:{port}/ once startup completes. Ctrl+C to stop.", flush=True)
        server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port))
        server.run(sockets=[sock])


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("Setup cancelled. Use an interactive terminal for hidden input.") from None
    except subprocess.CalledProcessError:
        raise SystemExit("Python setup failed. Check the output above and retry with Python 3.12.") from None
