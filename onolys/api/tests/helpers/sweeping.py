"""`run_sweep` wired to the pipeline's start hand-offs the way `app.py` wires them."""

from onolys_api.pipeline.start import maybe_start_first_run, start_next_queued
from onolys_api.sessions import sweep
from onolys_api.utils.constants import BATCH


def run_sweep(db, blobs, queue, settings, now, batch=BATCH):
    return sweep.run_sweep(
        db, blobs,
        lambda uid: start_next_queued(db, queue, settings, uid),
        lambda uid, sid: maybe_start_first_run(db, queue, uid, sid, settings),
        settings, now, batch,
    )
