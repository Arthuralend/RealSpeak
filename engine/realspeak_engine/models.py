"""Where model weights live on disk, how big they are, and removing them.

Weights are downloaded by Hugging Face Hub into its standard cache
(``~/.cache/huggingface/hub`` unless HF_HOME / HF_HUB_CACHE say otherwise),
one folder per repository: ``models--<org>--<name>``.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .config import Settings

CHATTERBOX_REPOS = ["ResembleAI/chatterbox"]


def hf_cache_dir() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"]).expanduser()
    if os.environ.get("HF_HOME"):
        return Path(os.environ["HF_HOME"]).expanduser() / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def repo_dir(repo_id: str) -> Path:
    return hf_cache_dir() / ("models--" + repo_id.replace("/", "--"))


def _size(path: Path) -> int:
    total = 0
    if path.exists():
        # Count real files only (snapshots/ holds symlinks into blobs/)
        for p in path.rglob("*"):
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
    return total


def engine_repos(settings: Settings) -> dict[str, list[str]]:
    return {
        "omnivoice": [settings.omnivoice_model, settings.whisper_model],
        "chatterbox": list(CHATTERBOX_REPOS),
    }


def models_report(settings: Settings) -> dict:
    engines = {}
    for engine_id, repos in engine_repos(settings).items():
        items = []
        for repo in repos:
            d = repo_dir(repo)
            items.append({"repo": repo, "path": str(d), "downloaded": d.exists(), "bytes": _size(d)})
        engines[engine_id] = {
            "repos": items,
            "bytes": sum(i["bytes"] for i in items),
            "downloaded": all(i["downloaded"] for i in items),
        }
    return {"cache_dir": str(hf_cache_dir()), "engines": engines}


def delete_models(settings: Settings, engine_id: str) -> int:
    """Remove downloaded weights of one engine. Returns freed bytes."""
    repos = engine_repos(settings).get(engine_id)
    if repos is None:
        raise KeyError(engine_id)
    freed = 0
    for repo in repos:
        d = repo_dir(repo)
        freed += _size(d)
        shutil.rmtree(d, ignore_errors=True)
    return freed
