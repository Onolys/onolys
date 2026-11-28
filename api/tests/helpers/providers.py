"""Spies over the production evaluation path, configured with local fixture clients."""

from onolys_api.adapters.real import RealEvaluation
from onolys_api.config import Settings


class RecordingEvaluation(RealEvaluation):
    # Tests that deliberately corrupt results still pass through the worker's validator.
    validates_output = False

    def __init__(self):
        super().__init__(Settings(env="test", adapters="stub"))
        self.calls = 0

    async def run(self, ctx, transcript, speaker_map, params, progress_cb=None):
        self.calls += 1
        return await super().run(ctx, transcript, speaker_map, params, progress_cb)
