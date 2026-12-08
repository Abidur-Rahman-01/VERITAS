"""TCAV: twin-contrasted action value (see docs/superpowers/specs/2026-12-08-tcav-design.md).

Reads a v4-style study run directory read-only and measures, per evidence item, how the agent's
next action changes under no feedback, the real item, and an execution-verified information
twin. Run with ``python -m veritas.tcav <phase> --config configs/tcav/<file>.yaml``.
"""
