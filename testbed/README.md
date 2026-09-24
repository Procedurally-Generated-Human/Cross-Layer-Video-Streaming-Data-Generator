# Testbed

The Mininet testbed of *Seeing Through the Stack*. Installation, the network layout,
all `testbed.py` flags and the output format are documented in the repository's
top-level [README.md](../README.md).

Quick reference:

```bash
cd testbed
sudo python3 ./testbed.py --help
bash run_script.sh          # the full experiment sweep
```

`traces/` holds the bandwidth traces, `tc_*.sh` the queue-discipline scripts,
`caddy-config/` the Caddy server configs, `config/configure.json` the player template,
and `ds_gen.py` the post-processing script that merges a run's logs into CSVs.
