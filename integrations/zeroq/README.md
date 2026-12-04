# HostShift + zeroq Integration

HostShift serializes multi-host UI parity and 16 ms frame-budget runs into `zeroq` message envelopes and calls `zeroq`'s public CLI (`verify`, `repair`, `medallion`) so broken headers are repaired and frame drops route cleanly.
Run end to end: `python3 integrations/zeroq/example.py`

Limits: invokes the sibling `zeroq` Node CLI (`../zeroq/bin/zeroq-cli.mjs`) or `$ZEROQ_CLI` when present; uses `fixtures/mock_zeroq_cli.py` only when `allow_fixture_cli=True` is explicitly set for offline CI. Does not open live WebRTC peer sessions directly.
