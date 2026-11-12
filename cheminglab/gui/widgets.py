"""Reusable widgets: unit-aware numeric entry, unit-set manager, helpers."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QWidget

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


CALC_COLOR = "#0000c0"       # calculated by the program
INPUT_COLOR = "#000000"      # entered by the user
MISSING_BG = "#fff2a8"       # required input not yet entered

FIELD_WIDTH = 90             # px: every numeric entry field (fits "1.23456e+05")


def compact(w: QWidget, width: int | None = None) -> QWidget:
    """Keep an input at its natural (or a given) width instead of filling the row.

    QFormLayout and grid columns stretch any field whose horizontal size policy
    is not Fixed; inputs should be as wide as their content, not the window.
    """
    if width is not None:
        w.setFixedWidth(width)
    w.setSizePolicy(QSizePolicy.Fixed, w.sizePolicy().verticalPolicy())
    return w


class QuantityEdit(QWidget):
    """A numeric field that stores an SI value and shows it in display units.

    Three visual states make the origin of a number obvious:
      input      black on white - entered by the user (editable)
      calculated blue on gray   - computed by the program (read-only)
      missing    yellow         - required input that is still empty

    The value may be None (empty). `valueChanged` is emitted when the user
    commits a new value (a float in SI units, or None when cleared).
    """
    valueChanged = Signal(object)

    def __init__(self, um: UnitManager, qty: str, si_value=None, digits: int = 6,
                 width: int = FIELD_WIDTH, required: bool = False, parent=None):
        super().__init__(parent)
        self.um, self.qty, self.digits = um, qty, digits
        self.required = required
        self._si = None if si_value is None else float(si_value)
        self._calc = False
        self._invalid = False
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

    # ---------------------------------------------------------------- API
    def set_quantity(self, qty: str):
        self.qty = qty
        self.refresh()

    def value(self):
        return self._si

    def set_value(self, si):
        """Set a user-input value (None = empty)."""
        self._si = None if si is None else float(si)
        self._calc = False
        self._invalid = False
        self.edit.setReadOnly(False)
        self.refresh()

    def set_calculated(self, si):
        """Show a program-calculated value: blue, read-only (None = not available)."""
        self._si = None if si is None else float(si)
        self._calc = True
        self._invalid = False
        self.edit.setReadOnly(True)
        self.refresh()

    def is_calculated(self) -> bool:
        return self._calc

    def is_missing(self) -> bool:
        return self.required and not self._calc and self._si is None

    def setReadOnly(self, ro: bool):
        self.edit.setReadOnly(ro)

    def refresh(self):
        self.unit.setText(self.um.label(self.qty))
        if not self._invalid:
            self.edit.setText("" if self._si is None
                              else fmt_num(self.um.show(self.qty, self._si), self.digits))
        self._restyle()

    # ------------------------------------------------------------ internal
    def _restyle(self):
        if self._calc:
            role = "calc"
        elif self._invalid:
            role = "invalid"
        elif self.is_missing():
            role = "missing"
        else:
            role = "input"
        self.edit.setProperty("role", role)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)
        tip = {"calc": "Calculated by the program",
               "missing": "Required input",
               "invalid": "Not a number"}.get(role, "")
        self.edit.setToolTip(tip)

    def _commit(self):
        if self._calc:
            return
        txt = self.edit.text().strip().replace(",", ".")
        if txt == "":
            changed = self._si is not None
            self._si = None
            self._invalid = False
            self._restyle()
            if changed:
                self.valueChanged.emit(None)
            return
        try:
            si = self.um.si(self.qty, float(txt))
        except ValueError:
            self._invalid = True
            self._restyle()
            return
        self._invalid = False
        changed = self._si is None or abs(si - self._si) > 1e-12 * max(1.0, abs(si))
        self._si = si
        self.refresh()
        if changed:
            self.valueChanged.emit(si)


def calc_label(text: str = "—") -> QLabel:
    """A label for a program-calculated value (blue)."""
    lbl = QLabel(text)
    lbl.setProperty("role", "calc")
    return lbl


def hint(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("hint")
    lbl.setWordWrap(True)
    return lbl
