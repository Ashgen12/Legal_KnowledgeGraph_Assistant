import hashlib
import struct
from typing import List


class EmbeddingService:
    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def embed(self, text: str) -> List[float]:
        normalized = text.strip() if text and text.strip() else "<empty>"
        seed = normalized.encode("utf-8")
        digest = hashlib.sha256(seed).digest()

        vector: List[float] = []
        while len(vector) < self.dimensions:
            digest = hashlib.sha256(digest + seed).digest()
            for index in range(0, len(digest), 4):
                block = digest[index : index + 4]
                if len(block) < 4:
                    continue
                value = struct.unpack("!I", block)[0] / 4294967295.0
                vector.append((value * 2.0) - 1.0)
                if len(vector) >= self.dimensions:
                    break

        return vector
