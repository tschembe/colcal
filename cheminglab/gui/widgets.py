"""Reusable widgets: unit-aware numeric entry, unit-set manager, helpers."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from ..core import units


class UnitManager(QObject):
    """Holds the active display unit set; widgets re-render on change."""
    changed = Signal(str)

    def __init__(self, uset: str = "SI"):
        super().__init__()
        self.uset = uset

    def set(self, uset: str):
        if uset != self.uset:
            self.uset = uset
            self.changed.emit(uset)

    def label(self, qty):
        return units.label(qty, self.uset)

    def show(self, qty, si):
        return units.to_display(qty, self.uset, si)

    def si(self, qty, disp):
        return units.to_si(qty, self.uset, disp)

    def fmt(self, qty, si, digits=5):
        return fmt_num(self.show(qty, si), digits)


def fmt_num(v: float, digits: int = 5) -> str:
    if v is None:
        return ""
    if v == 0:
        return "0"
    a = abs(v)
    if 1e-3 <= a < 1e6:
        s = f"{v:.{digits}g}"
    else:
        s = f"{v:.{max(digits - 1, 1)}e}"
    return s


class QuantityEdit(QWidget):
    """A line edit that stores an SI value and shows it in display units.

    Emits `valueChanged(si_value)` when the user commits a valid entry.
    """
    valueChanged = Signal(float)

    def __init__(self, um: UnitManager, qty: str, si_value: float = 0.0,
                 digits: int = 6, width: int = 90, parent=None):
        super().__init__(parent)
        self.um, self.qty, self.digits = um, qty, digits
        self._si = float(si_value)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.edit = QLineEdit()
        self.edit.setFixedWidth(width)
        self.edit.setAlignment(Qt.AlignRight)
        self.unit = QLabel()
        self.unit.setMinimumWidth(56)
        lay.addWidget(self.edit)
        lay.addWidget(self.unit)
        lay.addStretch(1)
        self.edit.editingFinished.connect(self._commit)
        um.changed.connect(lambda _: self.refresh())
        self.refresh()

    def set_quantity(self, qty: str):
        self.qty = qty
        self.refresh()

    def value(self) -> float:
        return self._si

    def set_value(self, si: float):
        self._si = float(si)
        self.refresh()

    def setReadOnly(self, ro: bool):
        self.edit.setReadOnly(ro)

    def refresh(self):
        self.unit.setText(self.um.label(self.qty))
        self.edit.setText(fmt_num(self.um.show(self.qty, self._si), self.digits))
        self._mark(False)

    def _mark(self, bad: bool):
        self.edit.setProperty("invalid", bad)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)

    def _commit(self):
        txt = self.edit.text().strip().replace(",", ".")
        try:
            si = self.um.si(self.qty, float(txt))
        except ValueError:
            self._mark(True)
            return
        self._mark(False)
        if abs(si - self._si) > 1e-12 * max(1.0, abs(si)):
            self._si = si
            self.valueChanged.emit(si)
        self.edit.setText(fmt_num(self.um.show(self.qty, si), self.digits))


def hint(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("hint")
    lbl.setWordWrap(True)
    return lbl
