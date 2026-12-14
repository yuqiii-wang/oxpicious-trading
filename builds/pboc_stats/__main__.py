"""builds.pboc_stats — the PBoC monthly statistics build entry point (thin
delegate: the pipeline parses sys.argv itself, the cudf.pandas hook must
be installed before pandas is imported, so the pipeline module is
imported lazily inside run())."""
from __future__ import annotations

from _common.data_build import DataBuild


class PbocStatsBuild(DataBuild):
    allow_unknown_args = True  # pipeline parses sys.argv itself

    async def run(self) -> None:
        from builds.pboc_stats.pipeline import PbocStatsPipeline

        await PbocStatsPipeline().run()


if __name__ == "__main__":
    PbocStatsBuild().execute()
