#!/usr/bin/env python3
"""Update OilCode image names and immutable tags in a Kustomization."""

from __future__ import annotations

import re
import sys
from pathlib import Path


IMAGE_NAMES = ("api", "sim-engine", "assessor", "web")


def update(path: Path, registry: str, tag: str) -> None:
    content = path.read_text(encoding="utf-8")
    for image in IMAGE_NAMES:
        block = re.compile(
            rf"(?P<prefix>- name: oilcode/{re.escape(image)}\n"
            rf"\s+newName: ).*?(?P<middle>\n\s+newTag: ).*?(?=\n)",
        )
        content, count = block.subn(
            rf"\g<prefix>{registry}/{image}\g<middle>{tag}",
            content,
            count=1,
        )
        if count != 1:
            raise SystemExit(f"image block oilcode/{image} not found exactly once in {path}")
    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: update_image_tags.py KUSTOMIZATION REGISTRY TAG")
    update(Path(sys.argv[1]), sys.argv[2].rstrip("/"), sys.argv[3])
