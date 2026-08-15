# Copyright 2026 Ibrahem Marwani
# SPDX-License-Identifier: Apache-2.0
"""Generate example OPQCP packets as JSON metadata and hex frames.

Run from repository root:

    PYTHONPATH=src \
      python examples/example_packets.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coldlinkq import (
    decode_frame,
    make_cancel,
    make_load_macro,
    make_measure,
    make_run_macro,
    make_set_param,
    make_sync,
)


def main() -> None:
    packets = [
        make_sync(tile_id=1, sequence_id=1, execute_tick=0),
        make_load_macro(1, 1, 2, 10, "X90_Q0", ["Q0"], 32, 5_123_400_000, 0.35, 0.0),
        make_run_macro(1, 1, 3, 100, "X90_Q0"),
        make_set_param(1, 1, 4, 110, "Q0", "amplitude", 0.351),
        make_measure(1, 2, 5, 200, ["Q0", "Q1"], 800),
        make_cancel(1, 0, 6, 210, "operator_abort"),
    ]

    rows = []
    for packet in packets:
        frame = packet.encode()
        decoded = decode_frame(frame).packet
        rows.append(
            {
                "opcode": decoded.opcode.name,
                "tile_id": decoded.tile_id,
                "channel_group": decoded.channel_group,
                "sequence_id": decoded.sequence_id,
                "execute_tick": decoded.execute_tick,
                "payload": decoded.payload_json,
                "frame_hex": frame.hex(),
            }
        )
    print(json.dumps(rows, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
