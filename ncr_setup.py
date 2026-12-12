"""Run the documented source-checkout PATH helper."""

from _ncr_source import load

main = load("night_city_restore.setup.path").main

if __name__ == "__main__":
    raise SystemExit(main())
