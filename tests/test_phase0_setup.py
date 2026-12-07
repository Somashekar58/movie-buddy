"""Phase 0 setup verification tests."""

from pathlib import Path

from src.app.config import get_settings


def test_required_directories_exist() -> None:
    settings = get_settings()
    expected_dirs = [
        settings.project_root / "data",
        settings.project_root / "docs",
        settings.project_root / "src" / "ingest",
        settings.project_root / "src" / "app",
        settings.static_dir,
        settings.processed_dir,
        settings.chroma_dir,
        settings.project_root / "tests",
    ]
    for path in expected_dirs:
        assert path.is_dir(), f"Missing required directory: {path}"


def test_starter_dataset_and_env_files_exist() -> None:
    settings = get_settings()
    assert settings.data_file.is_file(), f"Missing dataset: {settings.data_file}"
    assert (settings.project_root / ".env").is_file(), "Missing .env file"
    assert (settings.project_root / ".env.example").is_file(), "Missing .env.example"
    assert (settings.project_root / "requirements.txt").is_file(), "Missing requirements.txt"


def test_gitignore_hides_env() -> None:
    gitignore = Path(__file__).resolve().parents[1] / ".gitignore"
    assert gitignore.is_file(), "Missing .gitignore"
    lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    assert ".env" in lines
    assert ".venv/" in lines


def test_free_dependencies_importable_and_no_torch() -> None:
    import chromadb  # noqa: F401
    import dotenv  # noqa: F401
    import fastapi  # noqa: F401
    import fastembed  # noqa: F401
    import groq  # noqa: F401
    import openpyxl  # noqa: F401
    import pandas  # noqa: F401
    import pydantic  # noqa: F401
    import uvicorn  # noqa: F401

    try:
        import torch  # noqa: F401
    except ImportError:
        torch_installed = False
    else:
        torch_installed = True

    assert not torch_installed, "PyTorch must not be installed (512 MB RAM constraint)"


def test_config_loads_settings() -> None:
    settings = get_settings()
    assert settings.embedding_model == "BAAI/bge-small-en-v1.5"
    assert settings.chroma_collection == "movie_buddy_titles"
    assert isinstance(settings.has_groq_key(), bool)
