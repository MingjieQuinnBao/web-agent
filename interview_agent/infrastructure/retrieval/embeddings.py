"""Versioned offline vector encoding with a replaceable encoder contract."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter
from importlib.metadata import version
from typing import Protocol


class Embedder(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    def encode(self, texts: list[str]) -> list[list[float]]: ...

    def encode_query(self, text: str) -> list[float]: ...


TOKEN = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")


class HashingEmbedder:
    """Dependency-free lexical embeddings for small offline corpora.

    This is a signed, normalized character/word feature vector. It supports
    Chinese and English retrieval, but is not a neural semantic model.
    """

    model_id = "hash-ngram-v1"

    def __init__(self, dimension: int = 2048):
        if dimension < 256 or dimension & (dimension - 1):
            raise ValueError("dimension must be a power of two and at least 256")
        self.dimension = dimension

    @staticmethod
    def _features(text: str) -> Counter[str]:
        normalized = unicodedata.normalize("NFKC", text).casefold()
        features: Counter[str] = Counter()
        for token in TOKEN.findall(normalized):
            if re.fullmatch(r"[\u3400-\u9fff]+", token):
                if len(token) == 1:
                    features["c:" + token] += 1
                for width in (2, 3):
                    for start in range(max(0, len(token) - width + 1)):
                        features["c:" + token[start:start + width]] += 1
            else:
                features["w:" + token] += 2
                if len(token) >= 6:
                    for start in range(len(token) - 2):
                        features["g:" + token[start:start + 3]] += 1
        return features

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dimension
            for feature, count in self._features(text).items():
                digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "little") & (self.dimension - 1)
                sign = 1 if digest[4] & 1 else -1
                vector[index] += sign * (1.0 + math.log(count))
            norm = math.sqrt(sum(value * value for value in vector))
            vectors.append([value / norm for value in vector] if norm else vector)
        return vectors

    def encode_query(self, text: str) -> list[float]:
        return self.encode([text])[0]


class FastEmbedEncoder:
    """Optional local ONNX neural embeddings; model weights stay on this machine."""

    def __init__(self, model_name: str = "BAAI/bge-small-zh-v1.5"):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError("install interview-agent[neural-retrieval] for FastEmbed") from exc
        known = {item["model"]: item for item in TextEmbedding.list_supported_models()}
        if model_name not in known:
            raise ValueError(f"unsupported FastEmbed model: {model_name}")
        self.model_id = "fastembed:" + version("fastembed") + ":" + model_name
        self.dimension = int(known[model_name]["dim"])
        self.model = TextEmbedding(model_name=model_name)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [vector.astype("float32").tolist() for vector in self.model.embed(texts)]

    def encode_query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed(text))).astype("float32").tolist()
