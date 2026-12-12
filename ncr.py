"""Run NCR from a checkout or with python -m ncr."""

from _ncr_source import load

main = load("night_city_restore.cli").main

if __name__ == "__main__":
    raise SystemExit(main())
