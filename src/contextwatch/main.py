from __future__ import annotations

import sys


def main() -> None:
    try:
        from contextwatch.tui.app import ContextWatchApp
    except ImportError as e:
        print(f"Missing dependency: {e}")
        print("Run: pip install -e .")
        sys.exit(1)

    app = ContextWatchApp()
    app.run()


if __name__ == "__main__":
    main()
