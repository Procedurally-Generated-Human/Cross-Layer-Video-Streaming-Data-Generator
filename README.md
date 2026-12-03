# Seeing Through the Stack

A Mininet testbed for running low-latency live video next to video-on-demand, VoIP and
bulk traffic over one bottleneck. The bottleneck can use pfifo, RED or CoDel, the
servers NewReno, CUBIC or BBR, over TCP or QUIC, and its rate follows real 4G/5G
bandwidth traces. The router, the QUIC servers and the players are all logged on the
same clock: queue statistics every millisecond, qlogs, and one line per segment from
each player.

This is the code behind the paper *Seeing Through the Stack: Cross-Layer Observability and
Forecasting in Video Streaming* (ACM SIGMETRICS 2027, [doi:10.1145/3857380](https://doi.org/10.1145/3857380);
see [Citation](#citation)).
The video players and the Mininet orchestration are built on the goDASH player and
goDASHbed testbed from University College Cork.

Linux only. Developed and run on Ubuntu 24.04 (amd64); the installer targets Ubuntu 22.04 and 24.04.

<details>
<summary><b>Paper abstract</b></summary>

Video streaming dominates Internet traffic and is controlled by tightly coupled feedback
loops across the application, transport, and network layers. Despite this coupling, most
measurement and prediction studies consider only a single layer in isolation, leaving
cross-layer predictability poorly understood. In this paper, we address this observability
gap by presenting a measurement-driven study of cross-layer predictability in video
streaming systems. We construct a large-scale, tightly synchronized dataset spanning
application, transport, and network layer signals under realistic adaptive streaming
workloads. Using this dataset, we compare single-layer and cross-layer forecasting across
streaming and network metrics such as throughput, stall-related behavior, and RTT, across
prediction horizons spanning milliseconds to seconds. This comparison reveals that
single-layer visibility fundamentally limits predictability at longer horizons, whereas
cross-layer models reduce mean absolute error by up to 26% and the relative frequency of
severe mispredictions by up to 35%. Underlying these gains, we find a clear
layer-to-horizon tradeoff: short-term behavior is dominated by application-layer state,
whereas longer-term predictability increasingly depends on transport- and network-layer
dynamics. Finally, we show that these predictability gains translate into improved
control: when integrated into adaptive bitrate (ABR) selection, cross-layer predictive ABR
improves normalized QoE by up to 15% over application-only ABR by suppressing
rebuffering-driven failures.

</details>

---

## What is in an experiment

```
   h1  VoD server  ──┐                                  ┌──  h2  VoD client
   ls  live server ──┼── s1 ═════ bottleneck ═════ s0 ──┼──  h3  live client
   bs  bulk server ──┘                                  ├──  bc  bulk client
                                                        └──  hN  VoIP client
```

The s1–s0 link is the bottleneck. Its base rate comes from `--bw-net`, its delay from
`--delay` and its queue from `--aqmalgorithm`; during the run the rate is re-shaped
every second from a 4G/5G trace in `testbed/traces/`.

| Flow | Server | Client | Transport |
|---|---|---|---|
| VoD | `h1` = `www.godashbed.org` (Caddy for TCP, proxygen `hq` for QUIC) | `h2`, `godash-vod`, 4-second segments (Tears of Steel), 60 s buffer | HTTPS or HTTP/3 |
| Live | `ls` = `www.godashbed2.org` (same server type) | `h3`, `godash-lll` with the `lol` low-latency algorithm, 2-second segments (Big Buck Bunny), 6 s buffer | HTTPS or HTTP/3 |
| Bulk | `bs`, aioquic HTTP/3 server | `bc`, aioquic client downloading a 100 MB file | HTTP/3 |
| VoIP | `h1` again: D-ITG `ITGSend` runs on the VoD server host, there is no separate VoIP server | `hN` (always the last host), D-ITG `ITGRecv` | RTP over UDP, G.711 |

`--voipclients N` still creates one VoIP host; N is the number of G.711 calls `ITGSend`
opens to it. Each run uses one trace file (its `DL_bitrate` column); `--numruns` repeats
the whole set of traces.

---

## Repository layout

| Path | What it is |
|---|---|
| `testbed/` | the testbed: `testbed.py`, bandwidth traces, `tc_*.sh` queue scripts, Caddy configs, analysis scripts |
| `godash-vod/` | the VoD player |
| `godash-lll/` | the low-latency live (LLL) player. Same source as `godash-vod/` except the bitrate table in `algorithms/lol.go` |
| `aioquic/` | aioquic example HTTP/3 server and client used for the bulk flow (its venv is created by the installer) |
| `D-ITG-2.8.1-r1023/` | D-ITG VoIP traffic generator source, patched to build with current GCC, built by the installer |
| `install.sh` | installer for Ubuntu 22.04 / 24.04 |
| `Makefile` | builds both players |

The players' own documentation (all flags, config file format, standalone use) is in
[godash-vod/README.md](godash-vod/README.md).

---

## Install

```bash
git clone <this repository> sigmetrics-paper
cd sigmetrics-paper
./install.sh              # apt packages, Go, consul, D-ITG, aioquic, /etc/hosts, builds the players
./install.sh content      # ~16 GB of DASH content into /var/www/html
./install.sh p1203        # ITU-T P.1203 QoE model (recommended: QoE is "on" in the default config)
./install.sh proxygen     # only for QUIC experiments (--tm quic); builds proxygen via vcpkg, 1h+ and ~10 GB
```

Requirements: Ubuntu 22.04 or 24.04 on amd64, `sudo`, about 20 GB of disk for the
content, plus 10 GB more for proxygen. Experiments run as root because Mininet needs it.

Each step can be re-run; finished parts are skipped. The core step keeps an existing
Go 1.21+, consul or D-ITG if it finds one.

**About Go versions.** The players pin quic-go v0.25, which only compiles with Go 1.16
to 1.18. You do not need an old Go: with any Go 1.21+ the `Makefile` sets `GOTOOLCHAIN`
so that `go` downloads and uses go1.17.8 for this build only. `make` builds both players;
`make clean` removes them.

---

## Run an experiment

```bash
cd testbed
sudo python3 ./testbed.py -b 10 --duration 100 --numruns 1 \
  --videoclients 2 --voipclients 1 --bulkclients 1 \
  --tm tcp --server WSGI --aqmalgorithm pfifo --ccalgorithm cubic \
  --abralgorithm conventional --abralgorithmlll lol \
  --debug on --terminalPrint on --collaborative off --cli off
```

| Flag | Meaning | Values |
|---|---|---|
| `-b`, `--bw-net` | bottleneck rate in Mbit/s used by the queue scripts (the trace then shapes it) | number, required |
| `--delay` | one-way delay of the bottleneck link in ms | number, default 10 |
| `--duration` | experiment length in seconds | number |
| `--numruns` | how many times to go through all trace files in `traces/` | number, default 1 |
| `--tm` | transport | `tcp` (HTTPS via Caddy) or `quic` (HTTP/3 via proxygen `hq`, needs `./install.sh proxygen`) |
| `--aqmalgorithm` | queue discipline on the bottleneck, set by `tc_fifo.sh`, `tc_red.sh`, `tc_codel.sh` | `pfifo`, `red`, `codel` |
| `--ccalgorithm` | congestion control of the QUIC servers (ignored for `--tm tcp`) | `newreno`, `cubic`, `bbr`, `none` |
| `--abralgorithm` | adaptation algorithm of the VoD client | `conventional`, `elastic`, `progressive`, `logistic`, `average`, `geometric`, `exponential`, `arbiter`, `bba`, `lol` |
| `--abralgorithmlll` | adaptation algorithm of the live client | same list, default `lol` |
| `--videoclients`, `--voipclients`, `--bulkclients` | how many of each flow to start | numbers |
| `--server` | `WSGI` (Caddy / proxygen) or `ASGI` (plain `python3 -m http.server`, TCP only) | default `WSGI` |
| `--collaborative` | goDASH's content sharing between clients through consul | `on`, `off` |
| `--cli` | build the network, then drop into the Mininet CLI instead of running | `on`, `off` |
| `--debug`, `--terminalPrint` | passed through to the players | `on`, `off` |

Full help: `sudo python3 ./testbed.py --help`.
[testbed/run_script.sh](testbed/run_script.sh) holds the complete sweep used in our
experiments: three queue disciplines times three congestion controllers, for two
algorithm pairs, five runs each.

Before starting the network the script checks for the built players, the aioquic venv
and (for QUIC) the `hq` binary, and says what is missing. If you keep any of them
elsewhere, point to them with the `GODASH_VOD_BIN`, `GODASH_LLL_BIN`, `AIOQUIC_DIR` or `HQ_BIN`
environment variables.

---

## What a run produces

Every run writes `testbed/output/R<run>/<YYYY-MM-DD-HH-MM-SS>/`:

| File or folder | Content |
|---|---|
| `trace_type.txt` | which trace file shaped this run |
| `bandwidth_trace_with_timestamps.csv` | the trace as applied, with the Unix time (ms) of each bandwidth change |
| `router.log` | `tc -s qdisc` output for the bottleneck queue, sampled every millisecond with a timestamp |
| `files/vod_client/logDownload.txt` | per-segment log of the VoD client: arrival time, delivery time, stall, representation, throughput, buffer level, RTT, protocol, QoE scores |
| `files/live_client/logDownload.txt` | same for the live client |
| `logs/log_file_client2.txt`, `log_file_client3.txt` | player debug logs (`--debug on`) |
| `config/configure_2.json`, `configure_3.json` | the exact player configs used |
| `qlog/`, `qloglll/` | server-side qlogs of the VoD and live QUIC servers (QUIC runs) |
| `*.qlog` in the run folder | qlogs of the bulk transfer |
| `voip/<timestamp>_summ_1_log_R<run>` | D-ITG summary of the VoIP flow; a `_stats_` file holds the time series |

---

## Clean and merge the data after a run

A run leaves a `tc` text log, qlogs, space-separated player logs and a CSV, on
different clocks. `testbed/ds_gen.py` turns each run under `testbed/output/` into one
time-aligned CSV:

```bash
cd testbed
python3 ds_gen.py
```

It needs `pandas` (installed by `install.sh`) and `jq` (`sudo apt install jq`).

Run it on the machine that ran the experiments, and before rebooting it. The qlogs use
the monotonic clock, and the script converts them to Unix time with the offset it
measures between the two clocks when it starts. After a reboot that offset is wrong.

Only QUIC runs are processed. A run needs `router.log`, both `files/*/logDownload.txt`
and the `qlog/` and `qloglll/` folders; anything else is skipped and listed at the end.
TCP runs have no qlogs, so they are always skipped.

### What it does to each run

It creates a `data/` folder in the run with one CSV per source, then merges them. The
first column of every intermediate CSV is `timestep`, Unix time in milliseconds.

| Source in the run folder | Cleaned CSV | What is kept |
|---|---|---|
| `router.log` | `router.csv` | queue discipline name, bytes and packets sent, drops, backlog in bytes and packets, per millisecond |
| `*.qlog` (bulk transfer) | `bulk_trans.csv` | `recovery:metrics_updated` events only (cwnd, bytes in flight, RTTs), pruned with `jq` |
| `files/vod_client/logDownload.txt` | `player_stats_client_vod.csv` | every per-segment column except `Codec`, `Seg_Repl` and `Protocol`; arrival time moved to the first column |
| `files/live_client/logDownload.txt` | `player_stats_client_lll.csv` | same for the live client |
| `qlog/` (VoD server) | `video_trans_vod.csv` | cwnd, bytes in flight, latest / smoothed / min RTT, congestion-control name; gaps before the first sample set to 0, later gaps forward-filled |
| `qloglll/` (live server) | `video_trans_lll.csv` | same for the live server |
| `bandwidth_trace_with_timestamps.csv` | copied as is | the shaped rate and when it changed |

The merge (`merge_client_data`) starts at the earliest timestamp of any source and keeps
100 s (`duration_seconds`). It puts every source on a 10 ms grid (`time_resolution_ms`)
by taking the nearest sample, so a segment log with one line every 2 to 4 s is repeated
along the grid and the 1 ms router log is subsampled. The sources are then joined on
that grid, with each column prefixed by where it came from (`router_`, `bulk_trans_`,
`player_stats_vod_`, `player_stats_lll_`, `video_trans_vod_`, `video_trans_lll_`,
`bw_trace_`), gaps are forward-filled, and the constant `FPS` and `Seg_Dur` columns and
the `file_source` helper columns are dropped. The result is `data/final.csv`, with
`timestamp_ms` as its first column.

Each `final.csv` is also copied to `testbed/final_csvs/final_R<run>_<timestamp>.csv`.
Those files, one per run, are the dataset used in the paper.

The VoIP logs under `voip/` are not merged. Read the D-ITG `_stats_` file directly if
you need them.

---

## Tuning the experiment

- **Traces.** Put CSV files with a `DL_bitrate` column (kbit/s, one row per second) in
  `testbed/traces/`; every file there is used once per run. The column name can be
  changed with `--bwKPI`. The included traces are cut from the UCC 4G and 5G datasets;
  the full datasets are in `testbed/4G-trace-library/` and `testbed/5G-trace-library/`
  as a source of further traces. Only `testbed/traces/` is read by the testbed.
- **Content and URLs.** The VoD client streams `tos_4sec_main` from `www.godashbed.org`
  and the live client `bbb_2sec_main` from `www.godashbed2.org`; both URLs are set in
  `modify_dict()` in `testbed.py`. Other content from the UCC dataset can be fetched
  the same way `install.sh content` does it: `wget -r` of the dataset folder into `/var/www/html`.
- **Player settings.** `testbed/config/configure.json` is the template for both clients;
  the script overrides the algorithm, buffer size (60 s VoD, 6 s live), duration, URL and
  transport per client.
- **Bottleneck queues.** `tc_fifo.sh`, `tc_red.sh` and `tc_codel.sh` set up an HTB class
  at `--bw-net` with the chosen qdisc underneath; edit them to change queue limits or
  RED/CoDel parameters.
- **The `lol` algorithm.** Lives in `godash-lll/algorithms/lol.go`. The bitrate table near the
  end of the file must match the representations of the content the live client streams.

---

## Troubleshooting

- *`Missing prerequisites`* at start: run `make` (players), `./install.sh` (aioquic) or
  `./install.sh proxygen` (hq) as the message says.
- *Mininet fails to start or complains about the controller*: `sudo mn -c`, and make sure
  the `openvswitch-testcontroller` service is stopped (the installer disables it).
- *Clients download nothing*: check that `/var/www/html/tos_4sec_main` and
  `/var/www/html/bbb_2sec_main` exist and that `/etc/hosts` maps `www.godashbed.org` to
  `10.0.0.1` and `www.godashbed2.org` to `10.0.2.0`.
- *P.1203 column is empty or zero*: run `./install.sh p1203` and accept its licence once, as
  the installer explains.
- *`quic-go doesn't build on Go 1.19 yet`*: you ran `go build` directly with a modern Go.
  Use `make`, which pins the toolchain.

---

## Citation

If you use this testbed or its data in your work, please cite the paper:

> Mohammad Parsa Toopchinezhad, Jashanjot Singh Sidhu, and Abdelhak Bentaleb. 2026.
> *Seeing Through the Stack: Cross-Layer Observability and Forecasting in Video Streaming.*
> Proc. ACM Meas. Anal. Comput. Syst. 10, 3, Article 77 (December 2026), 37 pages.
> https://doi.org/10.1145/3857380

```bibtex
@article{10.1145/3857380,
author = {Toopchinezhad, Mohammad Parsa and Sidhu, Jashanjot Singh and Bentaleb, Abdelhak},
title = {Seeing Through the Stack: Cross-Layer Observability and Forecasting in Video Streaming},
year = {2026},
issue_date = {December 2026},
publisher = {Association for Computing Machinery},
address = {New York, NY, USA},
volume = {10},
number = {3},
url = {https://doi.org/10.1145/3857380},
doi = {10.1145/3857380},
abstract = {Video streaming dominates Internet traffic and is controlled by tightly coupled feedback loops across the application, transport, and network layers. Despite this coupling, most measurement and prediction studies consider only a single layer in isolation, leaving cross-layer predictability poorly understood. In this paper, we address this observability gap by presenting a measurement-driven study of cross-layer predictability in video streaming systems. We construct a large-scale, tightly synchronized dataset spanning application, transport, and network layer signals under realistic adaptive streaming workloads. Using this dataset, we compare single-layer and cross-layer forecasting across streaming and network metrics such as throughput, stall-related behavior, and RTT, across prediction horizons spanning milliseconds to seconds. This comparison reveals that single-layer visibility fundamentally limits predictability at longer horizons, whereas cross-layer models reduce mean absolute error by up to 26\% and the relative frequency of severe mispredictions by up to 35\%. Underlying these gains, we find a clear layer-to-horizon tradeoff: short-term behavior is dominated by application-layer state, whereas longer-term predictability increasingly depends on transport- and network-layer dynamics. Finally, we show that these predictability gains translate into improved control: when integrated into adaptive bitrate (ABR) selection, cross-layer predictive ABR improves normalized QoE by up to 15\% over application-only ABR by suppressing rebuffering-driven failures.},
journal = {Proc. ACM Meas. Anal. Comput. Syst.},
month = dec,
articleno = {77},
numpages = {37},
keywords = {cross-layer, video streaming, quic, forecasting, machine learning}
}
```

The players and the Mininet orchestration build on goDASH and goDASHbed, whose authors
ask that the following also be cited:

- D. Raca, M. Manifacier, and J.J. Quinlan. *goDASH - GO accelerated HAS framework for
  rapid prototyping.* 12th International Conference on Quality of Multimedia Experience
  (QoMEX), Athlone, Ireland, 26-28 May 2020.
- John O'Sullivan, D. Raca, and Jason J. Quinlan. *Demo Paper: godash 2.0 - The Next
  Evolution of HAS Evaluation.* 21st IEEE International Symposium On A World Of Wireless,
  Mobile And Multimedia Networks (IEEE WoWMoM 2020), Cork, Ireland, 31 August - 3 September
  2020.

The bandwidth traces in `testbed/traces/`, and the full trace libraries in
`testbed/4G-trace-library/` and `testbed/5G-trace-library/`, are from the UCC MISL
4G and 5G datasets. If you use them, cite:

- D. Raca, J.J. Quinlan, A.H. Zahran, and C.J. Sreenan. *Beyond Throughput: a 4G LTE
  Dataset with Channel and Context Metrics.* 9th ACM Multimedia Systems Conference
  (MMSys 2018), Amsterdam, Netherlands, 12-15 June 2018. https://doi.org/10.1145/3204949.3208123
- D. Raca, D. Leahy, C.J. Sreenan, and J.J. Quinlan. *Beyond Throughput, The Next
  Generation: a 5G Dataset with Channel and Context Metrics.* 11th ACM Multimedia Systems
  Conference (MMSys 2020), Istanbul, Turkey, 8-11 June 2020. https://doi.org/10.1145/3339825.3394938

## License

GPL v3. The TLS certificates under `godash-*/http/certs/` are self-signed test
certificates for the testbed hostnames only.
