# SPDX-License-Identifier: GPL-3.0-or-later
"""Estado puro de edición. El adaptador Tk es el único propietario."""
from dataclasses import dataclass, field
from ..generation.controls import merge, recipe

@dataclass
class Draft:
    revision: int
    committed: dict
    height: float | None
    values: dict = field(init=False)
    target_height: float | None = field(init=False)
    seq: int = 0
    displayed: int = -1
    inflight: int | None = None
    pending: bool = True
    saving: tuple | None = None

    def __post_init__(self):
        self.committed = dict(self.committed)
        self.values = dict(self.committed)
        self.target_height = self.height

    @property
    def dirty(self):
        return self.values != self.committed or self.target_height != self.height

    def edit(self, changes=None, *, height_changed=False, height=None):
        changes = changes or {}
        values = merge(self.values, changes)
        recipe(values)
        target = self.target_height
        if "height" in changes:
            target = None
        if height_changed:
            if height is not None and not 1.2 <= height <= 2.2:
                raise ValueError("Altura: 1.2–2.2 m")
            target = height
        if values == self.values and target == self.target_height:
            return False
        self.values, self.target_height = values, target
        self.seq += 1
        self.pending = True
        return True

    def patch(self):
        changes = {k: v for k, v in self.values.items() if v != self.committed[k]}
        return changes, {"height_changed": self.target_height != self.height or
                         ("height" in changes and self.target_height is not None),
                         "height": self.target_height}

    def take(self):
        if self.inflight is not None or not self.pending:
            return None
        self.inflight, self.pending = self.seq, False
        return self.seq, self.revision, self.patch()

    def receive(self, seq):
        if seq != self.inflight:
            return False
        self.inflight = None
        if seq != self.seq:
            return False
        self.displayed = seq
        return True

    def begin_save(self):
        if not self.dirty or self.saving is not None:
            return None
        self.saving = (self.seq, dict(self.values), self.target_height)
        return self.revision, self.patch()

    def accept_save(self, revision, values, height):
        sent_seq, sent, target = self.saving
        already_displayed = (self.displayed == sent_seq and self.inflight is None and
                             self.seq == sent_seq and sent == values and target == height)
        # Conserva solamente las ediciones posteriores al envío; acepta altura resuelta.
        newer = {k: v for k, v in self.values.items() if v != sent[k]}
        new_height = self.target_height if self.target_height != target else height
        self.revision, self.committed, self.height = revision, dict(values), height
        self.values = merge(values, newer)
        self.target_height = new_height
        self.saving = None
        self.seq += 1
        self.pending = not already_displayed
        if already_displayed:
            self.displayed = self.seq

    def rebase(self, revision, values, height, *, force=False):
        changes, options = self.patch()
        conflicts = [k for k in changes if values[k] != self.committed[k] and values[k] != changes[k]]
        if options["height_changed"] and height != self.height and height != self.target_height:
            conflicts.append("altura")
        if conflicts and not force:
            return conflicts
        self.revision, self.committed, self.height = revision, dict(values), height
        self.values = merge(values, changes)
        if not options["height_changed"]:
            self.target_height = height
        self.saving = None
        self.seq += 1
        self.pending = True
        return []

    def revert(self):
        self.values = dict(self.committed)
        self.target_height = self.height
        self.saving = None
        self.seq += 1
        self.pending = True
