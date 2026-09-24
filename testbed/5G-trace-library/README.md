# 5G trace library

This folder is a copy of the **UCC MISL 5G dataset** (University College Cork,
Mobile and Internet Systems Laboratory). It is included unchanged as a source of
bandwidth traces for the testbed; the testbed itself only reads `testbed/traces/`.

Upstream: https://github.com/uccmisl/5Gdataset

Each CSV is one measurement run on an Irish mobile operator, one row per second,
with throughput (`DL_bitrate`, `UL_bitrate` in kbit/s), channel metrics (RSRP,
RSRQ, SNR, CQI, RSSI), ping statistics, cell information and GPS context. Runs are
grouped by application (`Download`, `Netflix`, `Amazon_Prime`) and then by mobility
pattern (`Static`, `Driving`).

To use one of these traces in the testbed, copy it into `testbed/traces/`. The
testbed reads the `DL_bitrate` column (or the column named with `--bwKPI`).

## Citation

The dataset is the work of its authors and is redistributed here for convenience.
If you use it, cite:

> D. Raca, D. Leahy, C.J. Sreenan, and J.J. Quinlan.
> *Beyond Throughput, The Next Generation: a 5G Dataset with Channel and Context Metrics.*
> 11th ACM Multimedia Systems Conference (MMSys 2020), Istanbul, Turkey,
> 8-11 June 2020. https://doi.org/10.1145/3339825.3394938

```bibtex
@inproceedings{raca2020beyond,
  author    = {Raca, Darijo and Leahy, Dylan and Sreenan, Cormac J. and Quinlan, Jason J.},
  title     = {Beyond Throughput, The Next Generation: a {5G} Dataset with Channel and Context Metrics},
  booktitle = {Proceedings of the 11th ACM Multimedia Systems Conference (MMSys '20)},
  year      = {2020},
  address   = {Istanbul, Turkey},
  doi       = {10.1145/3339825.3394938}
}
```

See the upstream repository for the dataset's licence terms.
