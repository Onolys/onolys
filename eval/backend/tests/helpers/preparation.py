"""Consume one preparation task while leaving its scheduler ticks in the test queue."""

from onolys_eval_backend.runs.preparation import dispatch_preparation


def take_preparation_task(services, launch_id):
    pending = services.queue.transport.pending
    for index, task in enumerate(pending):
        if task.kind == "prepare" and task.payload["launch_id"] == launch_id:
            return pending.pop(index)
    return None


def prepare_seeded_launch(services, launch_id):
    task = take_preparation_task(services, launch_id)
    assert task is not None
    dispatch_preparation(services, task.payload)
