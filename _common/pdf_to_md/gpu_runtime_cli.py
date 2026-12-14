"""``python -m _common.pdf_to_md.gpu_runtime_cli`` — the command line of
:mod:`_common.pdf_to_md.gpu_runtime`, the engine under
``scripts/pdf_gpu_runtime_setup.sh``:

    python -m _common.pdf_to_md.gpu_runtime_cli --check        # exit 0 when healthy
    python -m _common.pdf_to_md.gpu_runtime_cli --if-missing   # rebuild only when it fails
    python -m _common.pdf_to_md.gpu_runtime_cli --setup        # rebuild even when healthy

A module of its own, and not ``-m _common.pdf_to_md.gpu_runtime``:
``-m`` imports the package first, whose ``converter`` already imports
``gpu_runtime`` — Python would then execute a SECOND copy of the module
as ``__main__`` (the runpy warning), and the two copies would not share
the per-process cache.
"""
from __future__ import annotations

import logging
import sys
from typing import List

from _common.pdf_to_md.gpu_runtime import GpuRuntimeCli


def main(argv: List[str]) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return GpuRuntimeCli(argv).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
