"""Undoable commands. Every change to the document goes through one of these."""

from __future__ import annotations

from PySide6.QtGui import QUndoCommand

from .model import EditObject, Removal


class AddObjects(QUndoCommand):
    def __init__(self, editor, page_id: str, objs: list[dict], removals: list[dict] | None = None,
                 text: str = "Add", applied: bool = False):
        super().__init__(text)
        self.editor = editor
        self.page_id = page_id
        self.objs = objs
        self.removals = removals or []
        self._skip_first = applied  # objects already placed in the model by the tool

    def redo(self) -> None:
        pm = self.editor.page(self.page_id)
        if self._skip_first:
            self._skip_first = False
        else:
            existing = {o.id for o in pm.objects}
            for d in self.objs:
                if d["id"] not in existing:
                    pm.objects.append(EditObject.from_dict(d))
            for r in self.removals:
                pm.removals.append(Removal(**r))
        self.editor.page_changed(self.page_id, rerender=bool(self.removals), select=[d["id"] for d in self.objs])

    def undo(self) -> None:
        pm = self.editor.page(self.page_id)
        ids = {d["id"] for d in self.objs}
        pm.objects = [o for o in pm.objects if o.id not in ids]
        owners = {r["owner"] for r in self.removals}
        if owners:
            pm.removals = [r for r in pm.removals if r.owner not in owners]
        self.editor.page_changed(self.page_id, rerender=bool(self.removals))


class RemoveObjects(QUndoCommand):
    def __init__(self, editor, page_id: str, ids: list[str], text: str = "Delete"):
        super().__init__(text)
        self.editor = editor
        self.page_id = page_id
        pm = editor.page(page_id)
        self.entries = sorted((pm.index_of(i), pm.find(i).to_dict()) for i in ids if pm.find(i) is not None)

    def redo(self) -> None:
        pm = self.editor.page(self.page_id)
        ids = {d["id"] for _i, d in self.entries}
        pm.objects = [o for o in pm.objects if o.id not in ids]
        self.editor.page_changed(self.page_id)

    def undo(self) -> None:
        pm = self.editor.page(self.page_id)
        for index, d in self.entries:
            pm.objects.insert(min(index, len(pm.objects)), EditObject.from_dict(d))
        self.editor.page_changed(self.page_id, select=[d["id"] for _i, d in self.entries])


class ChangeObjects(QUndoCommand):
    """Replace object states (geometry, style, text...)."""

    def __init__(self, editor, page_id: str, pairs: list[tuple[dict, dict]], text: str = "Edit", merge_id: int = -1):
        super().__init__(text)
        self.editor = editor
        self.page_id = page_id
        self.pairs = pairs
        self._merge_id = merge_id

    def _apply(self, states: list[dict]) -> None:
        pm = self.editor.page(self.page_id)
        for d in states:
            target = pm.find(d["id"])
            if target is not None:
                target.__dict__.update(EditObject.from_dict(d).__dict__)
        self.editor.page_changed(self.page_id, select=None)

    def redo(self) -> None:
        self._apply([after for _b, after in self.pairs])

    def undo(self) -> None:
        self._apply([before for before, _a in self.pairs])

    def id(self) -> int:
        return self._merge_id

    def mergeWith(self, other) -> bool:
        if not isinstance(other, ChangeObjects) or other.page_id != self.page_id:
            return False
        if [b["id"] for b, _a in self.pairs] != [b["id"] for b, _a in other.pairs]:
            return False
        self.pairs = [(b, a) for (b, _x), (_y, a) in zip(self.pairs, other.pairs)]
        return True


class ReorderObjects(QUndoCommand):
    def __init__(self, editor, page_id: str, before: list[str], after: list[str], text: str = "Arrange"):
        super().__init__(text)
        self.editor, self.page_id, self.before, self.after = editor, page_id, before, after

    def _apply(self, order: list[str]) -> None:
        pm = self.editor.page(self.page_id)
        pos = {oid: i for i, oid in enumerate(order)}
        pm.objects.sort(key=lambda o: pos.get(o.id, len(pos)))
        self.editor.page_changed(self.page_id)

    def redo(self) -> None:
        self._apply(self.after)

    def undo(self) -> None:
        self._apply(self.before)


class SetFormValue(QUndoCommand):
    def __init__(self, editor, page_id: str, index: int, old, new, text: str = "Fill form field"):
        super().__init__(text)
        self.editor, self.page_id, self.index, self.old, self.new = editor, page_id, index, old, new

    def _apply(self, value) -> None:
        pm = self.editor.page(self.page_id)
        if value is _UNSET:
            pm.form_values.pop(self.index, None)
        else:
            pm.form_values[self.index] = value
        self.editor.page_changed(self.page_id, rerender=True)

    def redo(self) -> None:
        self._apply(self.new)

    def undo(self) -> None:
        self._apply(self.old)


class _Unset:
    def __repr__(self) -> str:
        return "<unset>"


_UNSET = _Unset()
UNSET = _UNSET


class SetPages(QUndoCommand):
    """Structural page change (delete, insert, duplicate, reorder): swap the page list."""

    def __init__(self, editor, before: list, after: list, text: str, focus_index: int | None = None):
        super().__init__(text)
        self.editor, self.before, self.after, self.focus = editor, list(before), list(after), focus_index

    def redo(self) -> None:
        self.editor.doc.pages = list(self.after)
        self.editor.pages_changed(self.focus)

    def undo(self) -> None:
        self.editor.doc.pages = list(self.before)
        self.editor.pages_changed(self.focus)


class RotatePages(QUndoCommand):
    def __init__(self, editor, page_ids: list[str], delta: int, text: str = "Rotate pages"):
        super().__init__(text)
        self.editor, self.page_ids, self.delta = editor, page_ids, delta

    def _rotate(self, delta: int) -> None:
        for pid in self.page_ids:
            pm = self.editor.page(pid)
            if pm is not None:
                pm.rotation = (pm.rotation + delta) % 360
        self.editor.pages_changed(None, rotated=self.page_ids)

    def redo(self) -> None:
        self._rotate(self.delta)

    def undo(self) -> None:
        self._rotate(-self.delta)
