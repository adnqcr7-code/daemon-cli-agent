"""File-level checkpoints: snapshot before modify, restore on /undo.

Checkpoints are unintrusive - no git objects, no repository mutation, just
compressed copies of the exact files an agent is about to change, stored
under ``.daemon/checkpoints/<timestamp>/`` with the original relative
paths. A rolling window keeps the most recent checkpoints.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import project_dir
from .errors import CheckpointError
from .events import emit as emit_event
from .log import audit, get_logger
from .security import is_within
from .tools.patches import unified_diff_text

_logger = get_logger("checkpoints")
_KEEP = 20
# Sidecar metadata inside each checkpoint dir, so a checkpoint created
# outside a full daemon run (no event-log entry) is still discoverable
# by `daemon undo` from disk alone. Distinctive name; only the exact
# root-level entry is treated as metadata, never a nested user file.
_META_NAME = ".daemon-checkpoint.json"
_ROOT_META_NAMES = {"created.json", _META_NAME}


@dataclass
class Checkpoint:
    id: str
    created: float
    files: list[str]      # workspace-relative paths
    reason: str
    created_files: list[str] = field(default_factory=list)  # paths that
    # did not exist when the checkpoint was taken; /undo deletes them

    @property
    def age_s(self) -> float:
        return time.time() - self.created


@dataclass
class RestoreReport:
    """What one restore actually did."""

    restored: int = 0
    deleted: int = 0
    deleted_paths: list[str] = field(default_factory=list)


class CheckpointManager:
    def __init__(self, workspace: Path, *, keep: int = _KEEP,
                 run_id: str | None = None) -> None:
        self.workspace = Path(workspace).resolve()
        self.root = project_dir(self.workspace) / "checkpoints"
        self.keep = keep
        # Event-kernel run id (v0.9.0 Phase 1): the session id of the
        # run creating checkpoints. None outside a run - then no
        # event is emitted, but the on-disk meta sidecar still makes
        # the checkpoint discoverable by `daemon undo`. Set by the
        # runtime at run() start.
        self.run_id = run_id

    def _dir(self, checkpoint_id: str) -> Path:
        return self.root / checkpoint_id

    async def create(self, files: list[Path], *, reason: str = "agent edit",
                   created: list[Path] | None = None) -> Checkpoint:
        """Snapshot the current content of ``files`` (skipping missing ones).

        ``created`` lists paths that did not exist yet when the checkpoint
        was taken (a write tool about to create them). They get no snapshot
        — there is nothing to restore — but their relative paths are
        recorded in ``created.json`` so :meth:`restore` can delete them
        again. Without this, /undo could never remove a file the agent
        created.
        """
        checkpoint_id = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time()*1000)%1000:03d}"
        target = self._dir(checkpoint_id)
        saved: list[str] = []
        created_rels: list[str] = []
        try:
            for path in files:
                if not path.exists() or not path.is_file():
                    continue
                rel = path.relative_to(self.workspace)
                destination = target / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                saved.append(str(rel))
            for path in created or ():
                try:
                    rel = path.relative_to(self.workspace)
                except ValueError:
                    continue  # outside the workspace: never tracked
                created_rels.append(str(rel))
            if created_rels:
                target.mkdir(parents=True, exist_ok=True)
                (target / "created.json").write_text(
                    json.dumps(sorted(set(created_rels))), "utf-8")
        except OSError as exc:
            raise CheckpointError(f"Checkpoint failed: {exc}") from exc
        if not saved and not created_rels:
            raise CheckpointError("Nothing to checkpoint (no existing files).")
        # Disk index sidecar (best effort): lets undo discover this
        # checkpoint even when no run_id meant no event was emitted.
        try:
            target.mkdir(parents=True, exist_ok=True)
            (target / _META_NAME).write_text(json.dumps({
                "checkpoint_id": checkpoint_id,
                "files": saved,
                "created_files": sorted(set(created_rels)),
                "reason": reason,
                "workspace": str(self.workspace),
                "created_at": datetime.now(UTC).isoformat(),
            }), "utf-8")
        except OSError as exc:
            _logger.debug("checkpoint meta write failed: %s", exc)
        self._prune()
        audit("checkpoint-created", id=checkpoint_id, files=len(saved))
        emit_event(self.run_id, "checkpoint.created", {
            "checkpoint_id": checkpoint_id, "files": saved,
            "created_files": created_rels, "reason": reason,
            # The workspace, so `daemon undo` can index checkpoint
            # events per workspace (§2.5) — the kernel is the index,
            # the snapshots on disk are the byte storage.
            "workspace": str(self.workspace)})
        _logger.debug("checkpoint %s: %d files", checkpoint_id, len(saved))
        return Checkpoint(id=checkpoint_id, created=time.time(),
                          files=saved, reason=reason,
                          created_files=created_rels)

    def _created_files(self, directory: Path) -> list[str]:
        manifest = directory / "created.json"
        if not manifest.exists():
            return []
        try:
            data = json.loads(manifest.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        return [str(item) for item in data if isinstance(item, str)]

    def list(self) -> list[Checkpoint]:
        if not self.root.exists():
            return []
        checkpoints: list[Checkpoint] = []
        for entry in sorted(self.root.iterdir(), reverse=True):
            if not entry.is_dir():
                continue
            files = [str(path.relative_to(entry))
                     for path in entry.rglob("*")
                     if path.is_file()
                     and str(path.relative_to(entry)) not in _ROOT_META_NAMES]
            checkpoints.append(Checkpoint(
                id=entry.name, created=entry.stat().st_mtime, files=files,
                reason="", created_files=self._created_files(entry)))
        return checkpoints[: self.keep * 2]

    def latest(self) -> Checkpoint | None:
        checkpoints = self.list()
        return checkpoints[0] if checkpoints else None

    def _disk_index(self) -> list[dict[str, Any]]:
        """Checkpoints discoverable from the snapshot store alone.

        Covers checkpoints created outside a full daemon run
        (CheckpointManager with run_id=None): emit_event drops those,
        so they have no event-log entry. The meta sidecar supplies
        reason/files when present; older snapshots without one are
        still listed from their file tree.
        """
        found: list[dict[str, Any]] = []
        if not self.root.exists():
            return found
        for entry in self.root.iterdir():
            if not entry.is_dir():
                continue
            meta: dict[str, Any] = {}
            meta_path = entry / _META_NAME
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text("utf-8"))
                except (OSError, ValueError):
                    meta = {}
            # A sidecar naming another workspace is not ours to undo.
            if meta.get("workspace") not in (None, str(self.workspace)):
                continue
            files = meta.get("files")
            if not isinstance(files, list):
                files = [str(path.relative_to(entry))
                         for path in entry.rglob("*")
                         if path.is_file()
                         and str(path.relative_to(entry))
                         not in _ROOT_META_NAMES]
            created_at = meta.get("created_at") or datetime.fromtimestamp(
                entry.stat().st_mtime, UTC).isoformat()
            found.append({
                "checkpoint_id": entry.name,
                "files": list(files),
                "created_files": list(meta.get("created_files")
                                      or self._created_files(entry)),
                "reason": str(meta.get("reason", "")),
                "created_at": str(created_at),
                "event_id": None,
                "run_id": None,
                "source": "disk",
            })
        return found

    def list_undoable(self) -> list[dict[str, Any]]:
        """Undoable checkpoints for this workspace, newest first.

        Primary index: the kernel's checkpoint.created events (§2.5).
        Fallback/merge: the on-disk snapshot store, so checkpoints
        created outside a full run are undoable too. Event entries
        win on duplicate ids (they carry run/event provenance).
        """
        from .events import EventStore

        workspace = str(self.workspace)
        by_id: dict[str, dict[str, Any]] = {}
        for item in self._disk_index():
            by_id[item["checkpoint_id"]] = item
        for event in EventStore().read_by_type("checkpoint.created"):
            payload = event.payload
            if payload.get("workspace") != workspace:
                continue
            checkpoint_id = payload.get("checkpoint_id", "")
            if not checkpoint_id:
                continue
            by_id[checkpoint_id] = {
                "checkpoint_id": checkpoint_id,
                "files": list(payload.get("files") or []),
                "created_files": list(payload.get("created_files") or []),
                "reason": str(payload.get("reason", "")),
                "created_at": event.created_at,
                "event_id": event.id,
                "run_id": event.run_id,
                "source": "event",
            }
        indexed = list(by_id.values())
        indexed.sort(
            key=lambda item: (item["created_at"], item["checkpoint_id"]),
            reverse=True)
        return indexed

    def list_from_events(self) -> list[dict[str, Any]]:
        """Back-compat alias: undoable checkpoints (events + disk)."""
        return self.list_undoable()

    def resolve_undo(self, checkpoint_id: str | None) -> str:
        """Resolve an undo target: None means the latest checkpoint;
        an id must be undoable for this workspace (event-indexed or
        present in the on-disk snapshot store) and its snapshot must
        still exist on disk."""
        indexed = self.list_undoable()
        if checkpoint_id is None:
            if not indexed:
                raise CheckpointError(
                    "No checkpoints recorded for this workspace yet.")
            target = indexed[0]["checkpoint_id"]
        else:
            if checkpoint_id not in {item["checkpoint_id"]
                                     for item in indexed}:
                raise CheckpointError(
                    f"No checkpoint '{checkpoint_id}' for this "
                    f"workspace (see `daemon undo --list`).")
            target = checkpoint_id
        if not self._dir(target).exists():
            raise CheckpointError(
                f"Checkpoint '{target}' is indexed but its snapshot "
                f"is gone from disk (pruned) — it cannot be restored.")
        return target

    def _resolve(self, checkpoint_id: str) -> Path:
        if checkpoint_id == "latest":
            latest = self.latest()
            if latest is None:
                raise CheckpointError("No checkpoints exist yet.")
            checkpoint_id = latest.id
        directory = self._dir(checkpoint_id)
        if not directory.exists():
            raise CheckpointError(f"No checkpoint '{checkpoint_id}'.")
        return directory

    async def restore(self, checkpoint_id: str = "latest") -> int:
        """Copy checkpointed files back into the workspace.

        Files recorded as created after the checkpoint was taken are
        deleted again (workspace-contained only). Returns the number of
        files restored; use :meth:`restore_report` for the deletion count.
        """
        report = await self.restore_report(checkpoint_id)
        return report.restored

    async def restore_report(self, checkpoint_id: str = "latest") -> RestoreReport:
        """Restore snapshots and delete files created after the checkpoint."""
        directory = self._resolve(checkpoint_id)
        restored = 0
        for snapshot in directory.rglob("*"):
            if not snapshot.is_file():
                continue
            rel = snapshot.relative_to(directory)
            if str(rel) in _ROOT_META_NAMES:
                continue
            destination = self.workspace / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot, destination)
            restored += 1
        deleted_paths: list[str] = []
        for rel in self._created_files(directory):
            candidate = (self.workspace / rel).resolve()
            # Never delete outside the workspace (symlink escape guard) and
            # never delete a directory — only the exact file the agent made.
            if not is_within(candidate, self.workspace):
                continue
            if candidate.is_file():
                try:
                    candidate.unlink()
                except OSError:
                    continue
                deleted_paths.append(rel)
                self._remove_empty_parents(candidate.parent)
        audit("checkpoint-restored", id=checkpoint_id, files=restored,
              deleted=len(deleted_paths))
        return RestoreReport(restored=restored, deleted=len(deleted_paths),
                             deleted_paths=deleted_paths)

    def _remove_empty_parents(self, directory: Path) -> None:
        """Remove directories left empty by a deletion, up to the workspace."""
        current = directory
        while current != self.workspace and is_within(current, self.workspace):
            try:
                current.rmdir()  # only succeeds when empty
            except OSError:
                break
            current = current.parent

    def diff(self, checkpoint_id: str = "latest",
             limit: int = 400) -> list[tuple[str, str]]:
        """[(path, unified_diff)] between a checkpoint and the workspace."""
        directory = self._resolve(checkpoint_id)
        diffs: list[tuple[str, str]] = []
        for snapshot in sorted(directory.rglob("*")):
            if not snapshot.is_file():
                continue
            rel = str(snapshot.relative_to(directory))
            if rel in _ROOT_META_NAMES:
                continue
            current = self.workspace / rel
            old = snapshot.read_text("utf-8", errors="replace")
            new = (current.read_text("utf-8", errors="replace")
                   if current.exists() else "")
            if old != new:
                diffs.append((rel, unified_diff_text(old, new, rel)))
            if len(diffs) >= limit:
                break
        # Also report workspace files deleted since the checkpoint? Those
        # show up as old != "" with new == "" above.
        if len(diffs) < limit:
            # Files created after the checkpoint show up as pure additions.
            for rel in self._created_files(directory):
                current = self.workspace / rel
                if current.is_file():
                    new = current.read_text("utf-8", errors="replace")
                    diffs.append((rel, unified_diff_text("", new, rel)))
                if len(diffs) >= limit:
                    break
        return diffs

    def _prune(self) -> None:
        if not self.root.exists():
            return
        entries = sorted(
            (entry for entry in self.root.iterdir() if entry.is_dir()),
            key=lambda entry: entry.name, reverse=True)
        for stale in entries[self.keep:]:
            shutil.rmtree(stale, ignore_errors=True)
