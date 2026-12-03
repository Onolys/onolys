"""Spies over the production evaluation path, configured with local fixture clients."""

from onolys_api.pipeline.engine import RealEvaluation
from onolys_api.utils.config import Settings


class RecordingEvaluation(RealEvaluation):
    def __init__(self):
        super().__init__(Settings(env="test", adapters="stub"))
        self.calls = 0

    async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
        self.calls += 1
        return await super().run(ctx, transcript, speaker_map, params, progress_cb)
