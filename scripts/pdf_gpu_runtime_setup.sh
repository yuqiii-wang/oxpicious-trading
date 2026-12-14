#!/usr/bin/env bash
# The PDF layout engine's GPU runtime — pre-check and (re)build.
#
# The runtime is a venv beside the conda base (~/pdfgpu-venv by default)
# that carries the onnxruntime-gpu wheel: PyMuPDF's layout models run on
# the GPU inside it while the base environment — every resident server
# restarts onto it — keeps its CPU wheel
# (_common/pdf_to_md/gpu_runtime.py is this script's engine).
#
#   bash scripts/pdf_gpu_runtime_setup.sh            # pre-check; rebuild only when it fails
#   bash scripts/pdf_gpu_runtime_setup.sh --check    # pre-check only (exit 1 when unhealthy)
#   bash scripts/pdf_gpu_runtime_setup.sh --setup    # rebuild even when healthy
#
# The pre-check is a real one: the runtime's self-check runs in the
# runtime's own interpreter (onnxruntime imports, has the CUDA provider,
# and a CUDA session of a layout model can be BUILT with the libraries
# on the loader path — where a broken runtime actually fails).
#
# Idempotent, and one set-up at a time per host (a lock in the system
# temp directory, named after the runtime; a set-up that died leaves one
# that is taken over after two hours). The script runs by itself from
# two places: at every WSL boot (scripts/wsl_boot_services.sh, in the
# background — the fleet start never waits for it) and from a report
# crawler that finds the runtime missing — that crawler converts on the
# capped CPU meanwhile, and its pre-check's verdict is a row in the
# Monitor's Cautions tab. A set-up that fails records an ERROR caution
# of its own (source=service, filed under _common.pdf_to_md) pointing
# at this script's log.
#
# Exit 0 when the runtime is healthy (or nothing needed doing, or
# another set-up owns it); 1 otherwise.
# Override the runtime's location: PDF_TO_MD_GPU_PYTHON=<venv>/bin/python

set -u
_repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$HOME/miniconda3/etc/profile.d/conda.sh"
conda activate base
cd "$_repo"
action="${1:---if-missing}"

exec python -m _common.pdf_to_md.gpu_runtime_cli "$action"
