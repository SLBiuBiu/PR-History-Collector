import os
import re
from fractions import Fraction
from threading import Lock


def _positive(name: str) -> Fraction:
    raw = os.getenv(name, "")
    if re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16})?", raw) and (value := Fraction(raw)) > 0:
        return value
    raise ValueError(f"{name} must be a positive decimal")


class BudgetUnavailable(RuntimeError):
    """The next request would exceed the remaining balance."""


class Budget:
    """One invocation, measured in millionths of a dollar."""

    def __init__(self, prefix: str):
        self.remaining = _positive(prefix + "_BUDGET_USD") * 1_000_000
        self.input_rate = _positive(prefix + "_INPUT_USD_PER_MILLION")
        self.output_rate = _positive(prefix + "_OUTPUT_USD_PER_MILLION") if prefix == "AI" else 0
        self.lock = Lock()
        self.closed = False

    def reserve(self, text: str, maximum: int) -> Fraction:
        # Allow for chat framing in addition to a token per UTF-8 byte.
        amount = (len(text.encode()) + 128) * self.input_rate + maximum * self.output_rate
        with self.lock:
            if self.closed:
                raise RuntimeError("Model budget unavailable")
            if amount > self.remaining:
                raise BudgetUnavailable("Model budget unavailable")
            self.remaining -= amount
        return amount

    def settle(self, reserved: Fraction, inputs: int, outputs: int) -> None:
        actual = inputs * self.input_rate + outputs * self.output_rate
        with self.lock:
            self.remaining += reserved - actual
            if actual > reserved:
                self.closed = True
                raise RuntimeError("Model usage exceeded reservation")

    def halt(self) -> None:
        with self.lock:
            self.closed = True
