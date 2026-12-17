from __future__ import annotations

import logging
import sys

from PySide6 import QtWidgets

from config import OUTPUT_DIR
from dashboard.main_window import MainWindow


def main() -> int:
    for folder in ("videos", "events", "logs", "reports"):
        (OUTPUT_DIR / folder).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=OUTPUT_DIR / "logs" / "crossguard.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
        encoding="utf-8",
    )
    application = QtWidgets.QApplication(sys.argv)
    application.setApplicationName("CrossGuard")
    window = MainWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
