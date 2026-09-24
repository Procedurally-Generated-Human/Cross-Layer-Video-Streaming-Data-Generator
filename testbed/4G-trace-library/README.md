# 4G trace library

This folder is a copy of the **UCC MISL 4G LTE dataset** (University College Cork,
Mobile and Internet Systems Laboratory). It is included unchanged as a source of
bandwidth traces for the testbed; the testbed itself only reads `testbed/traces/`.

Upstream: https://github.com/uccmisl/4Gdataset

Each CSV is one measurement run on an Irish mobile operator (A or B), one row per
second, with throughput (`DL_bitrate`, `UL_bitrate` in kbit/s), channel metrics
(RSRP, RSRQ, SNR, CQI, RSSI), cell information and GPS context. Runs are grouped by
mobility pattern: `static`, `pedestrian`, `car`, `bus`, `train`.

To use one of these traces in the testbed, copy it into `testbed/traces/`. The
testbed reads the `DL_bitrate` column (or the column named with `--bwKPI`).

## Citation

The dataset is the work of its authors and is redistributed here for convenience.
If you use it, cite:

> D. Raca, J.J. Quinlan, A.H. Zahran, and C.J. Sreenan.
> *Beyond Throughput: a 4G LTE Dataset with Channel and Context Metrics.*
> 9th ACM Multimedia Systems Conference (MMSys 2018), Amsterdam, Netherlands,
> 12-15 June 2018. https://doi.org/10.1145/3204949.3208123

```bibtex
@inproceedings{raca2018beyond,
  author    = {Raca, Darijo and Quinlan, Jason J. and Zahran, Ahmed H. and Sreenan, Cormac J.},
  title     = {Beyond Throughput: a {4G} {LTE} Dataset with Channel and Context Metrics},
  booktitle = {Proceedings of the 9th ACM Multimedia Systems Conference (MMSys '18)},
  year      = {2018},
  address   = {Amsterdam, Netherlands},
  doi       = {10.1145/3204949.3208123}
}
```

See the upstream repository for the dataset's licence terms.
