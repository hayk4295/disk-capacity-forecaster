# Disk Capacity Forecaster

A Python CLI that samples a real local filesystem, persists observations in SQLite, and projects when its usage may cross a chosen threshold. It does not allocate space, delete files, or scan directory contents.

Requires Python 3.10+; no additional dependencies.

## Capture and report

From the repository directory:

    python forecast.py record --volume lab-volume --path .
    python forecast.py report --volume lab-volume --threshold 90 --window-days 30

The first command saves real filesystem measurements. It is safe to schedule periodically with your system’s task scheduler; use hourly or daily samples. The second command emits JSON. Use `--db /some/folder/capacity.sqlite3` before the subcommand for a dedicated file. Use a stable, unique volume name and never use the same name for unrelated filesystems. Private mount paths are not stored.

The report can show `insufficient_history`, `at_or_above_threshold`, `not_growing`, or `projected`. Projection requires at least three observations, spanning at least one hour, on the current capacity. The tool fits a linear slope over the last 1,000 eligible observations, discards observations before the most recent capacity change, and projects from the last actual observation. “Days from last sample” is not days from the moment of report generation unless you just recorded a sample.

Observations use the volume’s reported total and used bytes. A filesystem's reserved blocks, quotas, or managed storage rules may limit space earlier, and sudden growth is not modeled. Treat the estimate as a planning aid, not a guarantee. The tool cannot impose a timeout on an unresponsive mounted filesystem.

## Tests

    python -m unittest discover -v

Includes an actual local disk sample via the CLI and deterministic trend checks using synthetic time-series measurements.
