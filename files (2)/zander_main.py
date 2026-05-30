"""
ZANDER — Zero Autonomous Neural Defense and Encryption Resource
===============================================================
Entry point.

Usage
-----
  python zander_main.py

Prerequisites
-------------
  1. Install dependencies:
       pip install -r requirements.txt

  2. Set your Anthropic API key before running:
       Windows CMD:   set ANTHROPIC_API_KEY=sk-ant-...
       PowerShell:    $env:ANTHROPIC_API_KEY="sk-ant-..."
       Or create a .env file (see README.md).

  3. Run:
       python zander_main.py
"""

import os
import sys


def _check_api_key():
    """Give a clear error if the API key is missing rather than crashing later."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        # Try loading from a .env file in the same directory
        env_file = os.path.join(os.path.dirname(__file__), ".env")
        if os.path.exists(env_file):
            with open(env_file) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("ANTHROPIC_API_KEY="):
                        key = line.split("=", 1)[1].strip().strip('"').strip("'")
                        os.environ["ANTHROPIC_API_KEY"] = key
                        break

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "\n[ZANDER] ERROR: ANTHROPIC_API_KEY not set.\n"
            "\n  Windows CMD:   set ANTHROPIC_API_KEY=sk-ant-...\n"
            "  PowerShell:    $env:ANTHROPIC_API_KEY=\"sk-ant-...\"\n"
            "  Or create a .env file with:  ANTHROPIC_API_KEY=sk-ant-...\n"
        )
        sys.exit(1)


def main():
    _check_api_key()

    # Qt must be imported AFTER any environment setup
    from PyQt6.QtWidgets import QApplication
    from zander_ui import ZanderMainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("ZANDER")
    app.setOrganizationName("ZANDER-AI")

    # Keep the app alive when the window is minimized to tray later
    app.setQuitOnLastWindowClosed(True)

    window = ZanderMainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
