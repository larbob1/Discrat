"""PyInstaller entrypoint; maintains correct package imports after freezing."""
from discrat.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
