from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Generation:
    text: str
    input_tokens: int
    output_tokens: int


class Generator(Protocol):
    def generate(self, prompt: str, max_tokens: int) -> Generation: ...


class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...
