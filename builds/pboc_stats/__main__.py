"""builds.pboc_stats — the PBoC monthly statistics build entry point (thin
delegate: the pipeline parses sys.argv itself, the cudf.pandas hook must
be installed before pandas is imported, so the pipeline module is
imported lazily inside run())."""
from __future__ import annotations

from _common.data_build import DataBuild


class PbocStatsBuild(DataBuild):
    allow_unknown_args = True  # pipeline parses sys.argv itself

    def add_arguments(self, parser) -> None:
        # --archive is declared here so --help shows it; the pipeline
        # re-parses sys.argv on its OWN parser (which validates the
        # --archive vs --force/--date contract) — this outer parse never
        # consumes a flag the pipeline does not see again.
        self.add_archive_arg(parser)

    async def run(self) -> None:
        from builds.pboc_stats.pipeline import PbocStatsPipeline

        await PbocStatsPipeline().run()


if __name__ == "__main__":
    PbocStatsBuild().execute()
