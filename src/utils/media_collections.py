from dataclasses import dataclass
from pathlib import Path

COLLECTION_ROOT_ID = "/"


@dataclass
class CollectionInfo:
    id: str
    display_name: str
    display_path: str
    depth: int
    files_count: int


def normalize_collection_id(collection_id: str) -> str:
    """
    Normalize a collection identifier.
    - An empty value maps to the root collection.
    - Leading/trailing slashes are stripped except for the root.
    """
    if not collection_id:
        return COLLECTION_ROOT_ID
    cleaned = collection_id.strip().strip("/")
    return COLLECTION_ROOT_ID if cleaned == "" else cleaned


def collection_id_from_relative_path(relative_path: str) -> str:
    """
    Build collection id from a file path relative to the media root.
    Only direct parent folder counts; nested folders are distinct collections.
    """
    parent = Path(relative_path).parent
    if str(parent) in {"", "."}:
        return COLLECTION_ROOT_ID
    return normalize_collection_id(parent.as_posix())


def collection_id_from_dir(media_dir: Path, directory: Path) -> str:
    """Convert an absolute directory to a collection id relative to media_dir."""
    rel = directory.resolve().relative_to(media_dir.resolve())
    if not rel.parts:
        return COLLECTION_ROOT_ID
    return normalize_collection_id(rel.as_posix())


def describe_collections(index):
    """Include empty directories recorded by the media scan."""
    collections = [
        CollectionInfo(
            id=cid,
            display_name=Path(cid).name if cid != COLLECTION_ROOT_ID else cid,
            display_path="/" + cid.lstrip("/"),
            depth=len(Path(cid).parts) if cid != COLLECTION_ROOT_ID else 0,
            files_count=len(keys),
        )
        for cid, keys in index.items()
    ]
    collections.sort(key=lambda c: c.display_path)
    return collections, {item.id: item.display_name for item in collections}
