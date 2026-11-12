"""ColCal (Column Calculator) - launch the desktop application."""
import sys

from PySide6.QtWidgets import QApplication

from cheminglab.gui import style
from cheminglab.gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ColCal")
    style.apply(app)
    win = MainWindow()
    if len(sys.argv) > 1:
        from cheminglab.case import Case
        win.load_case(Case.load(sys.argv[1]), sys.argv[1])
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
