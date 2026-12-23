"""Runtime settings, read once from the environment.

Every default is the safe one: offline mock model, write tools off, loopback
address. A setting can only loosen a boundary when someone sets it explicitly.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    prompts_dir: Path
    reports_dir: Path
    database_url: str
    #: MCP write tools are not registered at all unless this is true (ADR-0006).
    mcp_writes: bool
    #: Identity of the MCP process. Set by the operator, never by the calling model.
    mcp_actor: str
    #: Host names the server answers to. Blocks DNS-rebinding against a local demo.
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "testserver")
    max_body_bytes: int = 256 * 1024

    @classmethod
    def from_env(cls) -> Settings:
        home = Path(os.environ.get("PBA_HOME", _REPO_ROOT))
        database = os.environ.get("PBA_DATABASE_URL")
        if database is None:
            # Kept outside the repository, so a demo session never dirties a clone.
            local = Path.home() / ".proof-before-autonomy"
            local.mkdir(parents=True, exist_ok=True)
            database = f"sqlite:///{(local / 'demo.db').as_posix()}"
        return cls(
            data_dir=home / "data",
            prompts_dir=home / "prompts",
            reports_dir=home / "reports",
            database_url=database,
            mcp_writes=os.environ.get("PBA_MCP_WRITES", "0") == "1",
            mcp_actor=os.environ.get("PBA_MCP_ACTOR", "learner"),
            allowed_hosts=tuple(
                os.environ.get("PBA_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")
            ),
        )


def canonical_hash(document: Any) -> str:
    """Hash JSON content, not bytes, so line-ending changes do not alter it."""
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 with Unix line endings on every platform."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
