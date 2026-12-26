"""Allow ``python -m arlab`` as an alias for the ``lab`` command."""

from arlab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
