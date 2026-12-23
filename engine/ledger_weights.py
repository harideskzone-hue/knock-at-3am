"""The learned order's weights, fitted on World A tuning seed 20261001 only (evals/fit.py,
evals/fit.json) and frozen on 23 Dec 2026 before World B was scored. Do not change without a
new world to test on."""

from __future__ import annotations

from engine.ledger import Weights

FROZEN = Weights(place=1.0, time=2.0, speed=0.0, failures=2.0)
