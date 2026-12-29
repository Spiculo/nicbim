# SPDX-License-Identifier: GPL-3.0-or-later
"""Project-side live state: records, model materialisation and checkpoint commits.

The transport and ordering live in `kimbim.live_client` and the relay. This module is the bridge
between a live operation and a real NicBim project. It writes the composed IFC for the app to reload;
incremental model apply is the next step after v0.
"""
from __future__ import annotations

from pathlib import Path

from . import live
from .project import NothingToCommit, Project
from .records import compose, state_hash, unshare


class LiveProject:
    def __init__(self, folder: str | Path, option: str = "", base: str = "HEAD",
                 work: str | Path | None = None):
        """`work`: a session worktree. Its `.kimbim/HEAD` names the branch, so a checkpoint does not
        switch the app's own option. Without it the project's own HEAD is used (headless use)."""
        if work is not None:
            work = Path(work)
            work.mkdir(parents=True, exist_ok=True)
            self.project = Project.open_worktree(Path(folder), work)
        else:
            self.project = Project.open(Path(folder))
        if option and self.project.current_branch() != option:
            self.project.switch(option)
        self.base = base
        self.records = self.project._records(base)
        self.settings = self.project.settings_at(base)
        self.conflicts: list[dict] = []

    def apply(self, op: dict) -> list[dict]:
        self.records, conflicts = live.apply_operation(self.records, op)
        self.conflicts.extend(conflicts)
        return conflicts

    def state_hash(self) -> str:
        return state_hash(self.records)

    def write_ifc(self, path: str | Path) -> Path:
        """Materialise the current live records as IFC for the app to reload."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        model = compose(self.records)
        unshare(model)  # one owner where IFC requires it
        model.write(str(target))
        return target

    def checkpoint(self, branch: str, message: str, author: tuple[str, str] | None = None) -> str:
        """Commit the current records on `branch` and return the commit id."""
        if not message.strip():
            raise ValueError("a checkpoint needs a message")
        if branch not in self.project.repo.branches():
            self.project.create_branch(branch)
        self.project.switch(branch)
        try:
            cid, _changes = self.project.commit(
                self.project.path / ".kimbim" / "live.ifc",
                message.strip(),
                author=author,
                records=self.records,
                settings=self.settings,
            )
        except NothingToCommit:
            # The branch already carries exactly these records (a second checkpoint of the same
            # session state, or a run that reached the same result): the existing commit is it.
            cid = self.project.repo.head()
            if not cid:
                raise
        return cid
