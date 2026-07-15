from __future__ import annotations

import copy
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent
PROJECTS_DIR = PROJECT_ROOT / "projects"
PROJECT_CONFIG_NAME = "project.yaml"
DEFAULT_PROJECT_SLUG = "rag-llm"
DEFAULT_PROJECT_NAME = "RAG for LLMs"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-v4-flash"


PATH_DEFAULTS = {
    ("output", "raw_papers"): "data/papers_raw.json",
    ("output", "paper_cards"): "data/paper_cards.jsonl",
    ("output", "db_path"): "database/papers.db",
    ("output", "outputs_dir"): "outputs",
    ("output", "log_dir"): "logs",
    ("incremental", "last_fetch_file"): "data/.last_fetch",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, allow_unicode=True, sort_keys=False)


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "survey"


def project_dir(slug: str) -> Path:
    return PROJECTS_DIR / slug


def project_config_path(slug: str) -> Path:
    return project_dir(slug) / PROJECT_CONFIG_NAME


def unique_slug(base_slug: str) -> str:
    slug = slugify(base_slug)
    candidate = slug
    index = 2
    while project_config_path(candidate).exists():
        candidate = f"{slug}-{index}"
        index += 1
    return candidate


def root_template_config() -> dict[str, Any]:
    config = load_yaml(PROJECT_ROOT / "config.yaml")
    config.setdefault("topic", "Retrieval-Augmented Generation for Large Language Models")
    config.setdefault("arxiv", {})
    config["arxiv"].setdefault("search_terms", [])
    config["arxiv"].setdefault("categories", [])
    config["arxiv"].setdefault("years_back", 2)
    config["arxiv"].setdefault("batch_size", 80)
    config["arxiv"].setdefault("target_papers", 120)
    config["arxiv"].setdefault("request_delay", 4.0)
    config.setdefault("incremental", {})
    config["incremental"].setdefault("lookback_days", 7)
    config["incremental"].setdefault("auto_merge", True)
    config.setdefault("html_fetch", {"enabled": False})
    config.setdefault("proxy", {"http": "", "https": ""})
    config.setdefault("mock", {"enabled": False, "paper_count": 25})
    return config


def with_project_defaults(
    config: dict[str, Any],
    *,
    slug: str,
    name: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    cfg = copy.deepcopy(config)
    cfg.setdefault("project", {})
    cfg["project"]["slug"] = slug
    cfg["project"]["name"] = name
    cfg["project"].setdefault("created_at", created_at or now_iso())
    cfg["project"]["updated_at"] = now_iso()

    cfg.setdefault("arxiv", {})
    cfg["arxiv"].setdefault("search_terms", [])
    cfg["arxiv"].setdefault("categories", [])
    cfg["arxiv"].setdefault("batch_size", 80)
    cfg["arxiv"].setdefault("target_papers", 120)
    cfg.setdefault("incremental", {})
    cfg["incremental"].setdefault("lookback_days", 7)
    cfg["incremental"].setdefault("auto_merge", True)
    cfg.setdefault("automation", {})
    cfg["automation"].setdefault("enabled", False)
    cfg.setdefault("output", {})
    cfg.setdefault("llm", {})
    cfg["llm"].setdefault("provider", "deepseek")
    cfg["llm"].setdefault("base_url", DEEPSEEK_BASE_URL)
    cfg["llm"].setdefault("model", DEFAULT_MODEL)

    for (section, key), default_value in PATH_DEFAULTS.items():
        cfg.setdefault(section, {})
        cfg[section][key] = default_value

    return cfg


def copy_if_exists(src: Path, dest: Path) -> None:
    if not src.exists() or dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def copytree_if_exists(src: Path, dest: Path) -> None:
    if not src.exists():
        return
    for source_path in src.rglob("*"):
        relative_path = source_path.relative_to(src)
        target_path = dest / relative_path
        if source_path.is_dir():
            target_path.mkdir(parents=True, exist_ok=True)
        elif not target_path.exists():
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, target_path)


def ensure_default_project() -> Path:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    slug = DEFAULT_PROJECT_SLUG
    target_dir = project_dir(slug)
    target_dir.mkdir(parents=True, exist_ok=True)

    cfg_path = project_config_path(slug)
    if not cfg_path.exists():
        cfg = with_project_defaults(
            root_template_config(),
            slug=slug,
            name=DEFAULT_PROJECT_NAME,
        )
        write_yaml(cfg_path, cfg)

    copy_if_exists(PROJECT_ROOT / "data" / "papers_raw.json", target_dir / "data" / "papers_raw.json")
    copy_if_exists(PROJECT_ROOT / "data" / "paper_cards.jsonl", target_dir / "data" / "paper_cards.jsonl")
    copy_if_exists(PROJECT_ROOT / "data" / ".last_fetch", target_dir / "data" / ".last_fetch")
    copy_if_exists(PROJECT_ROOT / "database" / "papers.db", target_dir / "database" / "papers.db")
    copytree_if_exists(PROJECT_ROOT / "outputs", target_dir / "outputs")
    return cfg_path


def list_projects() -> list[dict[str, Any]]:
    ensure_default_project()
    projects = []
    for cfg_path in sorted(PROJECTS_DIR.glob(f"*/{PROJECT_CONFIG_NAME}")):
        cfg = load_yaml(cfg_path)
        slug = cfg.get("project", {}).get("slug") or cfg_path.parent.name
        name = cfg.get("project", {}).get("name") or slug
        projects.append(
            {
                "slug": slug,
                "name": name,
                "dir": cfg_path.parent,
                "config_path": cfg_path,
                "config": cfg,
            }
        )
    return projects


def load_project_config(slug: str) -> dict[str, Any]:
    ensure_default_project()
    cfg_path = project_config_path(slug)
    cfg = load_yaml(cfg_path)
    name = cfg.get("project", {}).get("name") or slug
    return with_project_defaults(cfg or root_template_config(), slug=slug, name=name)


def save_project_config(slug: str, config: dict[str, Any]) -> Path:
    existing = load_yaml(project_config_path(slug))
    created_at = existing.get("project", {}).get("created_at")
    name = config.get("project", {}).get("name") or slug
    cfg = with_project_defaults(config, slug=slug, name=name, created_at=created_at)
    write_yaml(project_config_path(slug), cfg)
    return project_config_path(slug)


def create_project(
    *,
    name: str,
    topic: str,
    terms: list[str],
    categories: list[str],
    lookback_days: int,
    model: str,
) -> str:
    slug = unique_slug(name)
    cfg = with_project_defaults(root_template_config(), slug=slug, name=name)
    cfg["topic"] = topic
    cfg["arxiv"]["search_terms"] = terms
    cfg["arxiv"]["categories"] = categories
    cfg["incremental"]["lookback_days"] = int(lookback_days)
    cfg["llm"]["model"] = model
    save_project_config(slug, cfg)
    for subdir in ["data", "database", "outputs", "logs"]:
        (project_dir(slug) / subdir).mkdir(parents=True, exist_ok=True)
    return slug


def delete_project(slug: str) -> None:
    if slug == DEFAULT_PROJECT_SLUG:
        raise ValueError("默认演示项目不能删除。")
    target = project_dir(slug).resolve()
    projects_root = PROJECTS_DIR.resolve()
    if not target.exists():
        return
    if target.parent != projects_root:
        raise ValueError("项目路径不在 projects 工作区内。")
    shutil.rmtree(target)


def resolve_project_config(config_path: str | Path = "config.yaml") -> dict[str, Any]:
    path = Path(config_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path = path.resolve()
    cfg = load_yaml(path)
    if not cfg:
        cfg = root_template_config()

    base_dir = path.parent
    slug = cfg.get("project", {}).get("slug") or path.parent.name
    name = cfg.get("project", {}).get("name") or slug
    cfg = with_project_defaults(cfg, slug=slug, name=name)
    cfg["project"]["dir"] = str(base_dir)
    cfg["project"]["config_path"] = str(path)

    for section, key in PATH_DEFAULTS:
        value = cfg.get(section, {}).get(key)
        if not value:
            continue
        value_path = Path(str(value))
        if not value_path.is_absolute():
            value_path = base_dir / value_path
        cfg[section][key] = str(value_path.resolve())

    return cfg
