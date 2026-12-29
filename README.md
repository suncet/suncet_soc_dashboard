# SunCET SOC dashboard

[Open the public SOC dashboard](https://suncet.github.io/suncet_soc_dashboard/)

## Processing status and run history

Double-click **SunCET Status.command** on macOS or run
`python3 -B publisher/preview.py --open` from a Git clone. Open
[the local status preview](http://127.0.0.1:8061/). This view reads the
Jetson's five-minute reports from the GitHub feed branch. The machine must
have Git read access. No direct connection to the SOC is required.

The [publisher guide](publisher/README.md) covers GitHub Pages, the Jetson
timers, schedule format, image counts, release links and heartbeat warnings.

## Private operator diagnostics

Monitor the SunCET Science Operations Center Jetson from a local browser.
The dashboard shows the managed Level 0–4 inventory, scheduled service results,
collector counts, Dropbox queue, host resources and processing history.
Select any stage, service or run for details.

### Start diagnostics on macOS

Connect to the SOC network or VPN and verify the SSH host key. Configure
an SSH alias or use an identity from your agent. For the Finder launcher,
create an ignored `operator.local.json` next to dashboard.py with your
own connection details. For example, `{"host":"my-alias"}`. An optional
`identity` field accepts a path. Keep the actual key outside this directory.

Double-click **SunCET SOC.command** to open [the dashboard](http://127.0.0.1:8060/).
Alternatively use `python3 -B dashboard.py --host my-alias --open` with
Python 3.9+ and OpenSSH. Choose a different port with `--port 8061`. On the Jetson
itself, run `python3 -B dashboard.py --local` as the SOC operator.

### What the diagnostics mean

- **Connected** means the latest SSH sample succeeded. The default refresh
  interval is 30 seconds while the page is open. Multiple requests within
  five seconds share a result. If SSH fails, the last sample remains in
  memory with its original UTC time and a disconnected warning. Reconnect
  the VPN and refresh. A browser may throttle background tabs.
- **Processing levels** count files in the managed directories under
  `/srv/suncet/data`. Level 0 includes .tm, .uhf, .bin, .sctlm, .ccsds, .dat,
  .raw and .xband deliveries, including replays and ground tests. Higher
  levels include sidecars. Hidden files, temporary files, symlinks,
  processing manifests and _tests folders are excluded. Up to 30 groups
  appear per level, ordered by latest file modification. Totals include
  all groups. Counts alone cannot establish a backlog or successful decode.
- **Services** reads user systemd units and timers. The daily UHF, SatNOGS
  and Dropbox metadata jobs can be inactive after a successful exit.
  Dropbox products uses a path watcher and a retry timer. A successful retry
  can mean the queue was empty. A missing last exit after reboot is unknown.
  The monitor flags successful exits older than 26 hours for daily jobs
  or 35 minutes for the retry job. These are dashboard thresholds.
- **Jetson health** shows sampled CPU and GPU use, junction temperature
  (CPU fallback), uptime, memory and disk usage in decimal units. Storage
  warnings use the free-byte and inode thresholds from the operator's
  `~/.config/suncet/soc_operations.ini`. The monitor does not perform the
  operational preflight or write probe.
- **Run history** reads `processing_manifests/processing_run_*.json` at the
  data root and below the level, processing_runs, test_data, synthetic and
  benchmarks directories. Named, test and benchmark runs are distinct from
  managed pipeline runs. Outputs count files created or modified. A run
  still marked running or initialized after 24 hours is unconfirmed.
  Activity reflects manifests, so commands that do not write one are invisible.
  Manifests above 32 MiB or unreadable records raise a warning and are skipped.

### Diagnostics access and operation

The diagnostics server uses the Python standard library and serves only on the local
loopback interface. Anyone on the local machine who can access that port may
read the displayed metrics. Keep it local. The server streams `collector.py`
to the Jetson's system Python over SSH. This direct SSH check involves no remote install, service
restart, processing trigger or file transfer of raw data. SQLite counters use
read-only connections. Only selected summary fields and relative run folders
are returned. No invocation arguments, error messages, CTDB contents or
credentials are included. The collector never contacts AWS or Dropbox.

The SOC layout and units follow the
[SunCET processing pipeline](https://github.com/suncet/suncet_processing_pipeline)
and its operations runbook. This monitor requires Linux systemd with JSON
timer output on the target and access to the operator's user services.

## Test

```sh
python3 -B -m unittest discover -s tests -v
```

The tests use temporary fixtures without a Jetson connection.
