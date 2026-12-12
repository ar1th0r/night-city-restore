"""Run private setup from a checkout or with python -m ncr_install."""

from _ncr_source import load

main = load("night_city_restore.setup.install").main

if __name__ == "__main__":
    raise SystemExit(main())
