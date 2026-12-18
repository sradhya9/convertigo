"""Application entry point for Convertigo."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from convertigo.config.constants import APP_MUTEX_NAME, APP_NAME
from convertigo.ui.tray_app import ConvertigoTrayApp, create_tray_icon
from convertigo.utils.logger import setup_logging
from convertigo.windows.win32_utils import SingleInstanceGuard, set_windows_app_user_model_id


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convertigo desktop conversion utility")
    parser.add_argument(
        "--test-window",
        action="store_true",
        help="Open the temporary Drop-Zone & Engine Test Window on startup.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    logger = setup_logging()
    set_windows_app_user_model_id()

    guard = SingleInstanceGuard(APP_MUTEX_NAME)
    if not guard.acquire():
        app = QApplication(sys.argv)
        QMessageBox.information(
            None,
            APP_NAME,
            f"{APP_NAME} is already running in the Windows system tray.",
        )
        return 0

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(create_tray_icon(active=True))
    app.setQuitOnLastWindowClosed(False)

    controller = ConvertigoTrayApp(app)
    if args.test_window:
        controller.open_test_window()

    logger.info("Convertigo tray application started.")
    try:
        return app.exec()
    finally:
        controller.drag_detector.stop()
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
