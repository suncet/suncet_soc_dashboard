# Publishing the SOC status feed

The Jetson writes status summaries to the separate `feed` branch of this repository.
The Pages source is `main /docs`. A browser reads status and media from the public
raw feed every minute. The local preview uses Git on the loopback server for
authenticated access when the repository is private. Never give browser code
a GitHub token or SSH key. No site build is required for each heartbeat.

## Jetson configuration

- Copy the publisher scripts to `~/.local/share/suncet/soc-status`. The exporter
  uses system Python 3.9+ and the preview generator uses Pillow with OpenJPEG.
- Maintain a separate Git checkout named `feed` in this directory on branch
  `feed`, with an SSH origin for this repository, a verified GitHub host key,
  a repository-specific identity in local Git settings, and a nonpersonal
  commit name and noreply email. Preserve existing feed history when restoring.
  The timer pushes only to `refs/heads/feed` and never force-pushes.
- Set `SOC_CONFIG` to the full path of the chosen pipeline
  `config_files/config_default.ini` in the private environment file
  `~/.config/suncet/status/publisher.env`. The current source is the Jetson
  test-processing runtime. Update this path and the dashboard label when
  promoting a flight runtime. The software release comes from the adjacent
  version file or installed distribution, while version_pipeline is the
  Level 0.5 schema. Calibration and PSF identifiers appear only when reported.
- The user systemd units belong in `~/.config/systemd/user/`. Inspect them with
  `systemctl --user list-timers 'suncet-status*' 'suncet-previews*'`.
  Stop both publishers with
  `systemctl --user disable --now suncet-status.timer suncet-previews.timer`.
  For a local trial, run `python3 -B export.py --config "$SOC_CONFIG"`.
  It prints JSON, with no push. Review a change before enabling publication.

## Public fields and time interpretation

The dashboard reports the Jetson's sample time, not the browser fetch time.
Reports are expected every five minutes. A delay of ten minutes is yellow
and fifteen minutes is red. A fetch failure is independently flagged.
The last known sample remains visible on an open page. A delayed report
can indicate a network, GitHub or publisher problem as well as a Jetson outage.
No person is messaged automatically.

The pass column shows the scheduled X-band ID when a run is linked. Otherwise,
Custom run means a separate processing_runs folder (internal scope Named),
Test run covers test or synthetic inputs, Benchmark is a performance run,
and Pipeline covers standard processing folders. These are sources, not results.

Manifests map to unique public run references. The exporter retains previous
attempts in the last snapshot when the underlying files rotate. Counts cover
new or changed FITS images in a run, deduplicating standard L1–3 observation
times across levels. A skip or incremental run may legitimately write zero.
A success with fewer images than explicitly expected is partial. The processor's
own manifest remains authoritative. No arguments, host identities, private paths,
telemetry, packet definitions, tracebacks or source filenames are exported.

LASP links require a successful executed transfer receipt matching both the
product basename and digest. Transfer time measures completion of a verified
transfer, which can precede public web indexing. Latency uses the recorded
receipt time of the downlink, with planned end time marked as an estimate.
Unlinked historical attempts retain unknown latency and expected counts.

## Future X-band schedule

The optional input is `$suncet_data/soc/public_passes.json` under the managed
Jetson data root. Only include contacts and times cleared for public display.
Write it atomically. Each pass has a unique XB- numeric ID. Preserve the ID
when changing times. Associate every attempt using the pipeline's exact
run_id in `runs`. No inferred matching by time proximity.

```json
{
  "passes": [{
    "id": "XB-001",
    "start": "2027-03-17T14:52:00Z",
    "end": "2027-03-17T15:00:00Z",
    "process": "2027-03-17T15:05:00Z",
    "levels": ["0.5", "1", "2", "3"],
    "runs": [],
    "nominal_windows": [
      ["2027-03-17T14:10:00Z", "2027-03-17T14:30:00Z"],
      ["2027-03-17T14:35:00Z", "2027-03-17T15:00:00Z"]
    ]
  }]
}
```

The example expects 45 images. Windows are start-inclusive and end-exclusive,
must span whole minutes, and exclude safe mode and other non-nominal intervals.
Include imaging during downlink when applicable. For other modes or subsets
supply an integer `expected_images` instead. It takes precedence. If neither is
provided, the expected count stays unknown. Optional `received` supplies the
actual receipt timestamp. Set `cancelled` to true for cancelled contacts.

## LASP viewer

The Jetson checks the current and previous UTC month of public LASP flight
products hourly. It selects the last Level 3 JP2 observation in each UTC hour,
preferring the highest data version on ties. The feed shows at most 24 such
hours, retaining the last flight sequence during gaps. Older previews leave
the current feed but stay in Git history. The player never downloads a
mission-length index. The original image and folder links point to LASP.
No ground-test fallback or test calibration identifier is used.

The Jetson needs Linux flock for the brief, coordinated media index update.
A full mission viewer should use an external archive such as Helioviewer
after SunCET is registered there.

## Checks

```sh
python3 -B -m unittest discover -s publisher
node publisher/test_site.cjs
```

## Timeline and telemetry

The 72-hour timeline uses three UTC calendar days centered on the selected
date. Markers group nearby starts within one day. Today keeps the most recent
attempts across all dates visible even if the timeline is empty. Selecting a
date or Last activity filters the run list to that 72-hour interval.

The publisher reads the two SQLite indexes in read-only transactions and
checks the user systemd collectors. Both run daily at midnight UTC. The
collector badge reports a failure, disabled timer, active poll, missing
checkpoint or poll older than 26 hours independently of the Jetson heartbeat.
A new poll with no data leaves the last entry unchanged.

- **SatNOGS** shows the latest stored frame timestamp, latest local receipt
  insertion and the daily collection checkpoint. Decoded means that the
  local beacon decoder populated the decoded field. It makes no claim about
  Level 0.5 or science products.
- **LASP UHF ground network** shows latest source object modification time, latest
  local receipt completion and last successful S3 poll. The latest result
  covers all retained deliveries sharing the newest source second. Each
  requires matching input content in a Level 0.5 or pipeline manifest after
  receipt. Successful named runs count. Benchmarks are excluded, and tests
  are identified separately. The result follows the newest attempt for each
  file, while the retained total counts files with any verified success.
  A missing manifest is inconclusive. Links open the matching run summaries.

Times describe what the last successful collection could observe. Neither
panel performs live requests to upstream services. Only timestamps, counts,
status labels and the existing public run references enter the report.
