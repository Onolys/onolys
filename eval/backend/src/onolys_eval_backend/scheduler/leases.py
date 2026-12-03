"""Slot and tick leasing: provider slots plus the lease-fenced group tick."""

from google.cloud.firestore import DELETE_FIELD
from onolys_api.external.firestore.store import in_transaction

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES,
    TERMINAL_RUN_STATES,
)
from onolys_eval_backend.eval_cells import fold_cell_usage, folded_cell_snapshots
from onolys_eval_backend.eval_group import read_record


def _respect_cancel(saved, updates):
    if (saved.get("cancel_requested")
            and updates.get("status") in TERMINAL_RUN_STATES):
        status = "partial" if updates.get("done_units", 0) > 0 else "cancelled"
        return {**updates, "status": status}
    return updates


class LeaseOps:
    """Mixed into the repository; uses its `db`, `runs` and `slots`."""

    def claim_slot(self, provider, run_id, eval_run_id, cap, *, owner=None):
        ref = self.slots.document(provider)

        def claim(transaction):
            if owner:
                run = self.runs.document(eval_run_id).get(transaction=transaction).to_dict() or {}
                if (run.get('tick_owner') != owner or run.get('cancel_requested')
                        or run.get('status') not in ACTIVE_RUN_STATES):
                    return False
            snapshot = ref.get(transaction=transaction)
            holders = (snapshot.to_dict() or {}).get('holders', {}) if snapshot.exists else {}
            if run_id in holders:
                return True
            if len(holders) >= cap:
                return False
            if snapshot.exists:
                transaction.update(ref, {f'holders.{run_id}': eval_run_id})
            else:
                transaction.set(ref, {'holders': {run_id: eval_run_id}})
            return True

        return in_transaction(self.db, claim)

    def release_slot(self, provider, run_id, *, eval_run_id=None, owner=None):
        ref = self.slots.document(provider)

        def release(transaction):
            if owner:
                run = self.runs.document(eval_run_id).get(transaction=transaction).to_dict() or {}
                if run.get('tick_owner') != owner or run.get('status') not in ACTIVE_RUN_STATES:
                    return
            snapshot = ref.get(transaction=transaction)
            if snapshot.exists:
                transaction.update(ref, {f'holders.{run_id}': DELETE_FIELD})

        in_transaction(self.db, release)

    def get_slots(self, provider):
        return read_record(self.db, self.slots.document(provider)) or {'holders': {}}

    def claim_tick(self, run_id, n, at, owner, until):
        ref = self.runs.document(run_id)

        def claim(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('status') not in ACTIVE_RUN_STATES or run.get('tick_seq') != n:
                return 'noop'
            if run.get('tick_owner') and run.get('tick_lease_until', '') > at:
                return 'busy'
            transaction.update(ref, {
                'tick_seq': n + 1, 'last_tick_at': at,
                'tick_owner': owner, 'tick_lease_until': until,
            })
            return 'claimed'

        return in_transaction(self.db, claim)

    def save_tick(self, run_id, owner, updates, folded_ids=(), prices=None):
        ref = self.runs.document(run_id)

        def save(transaction):
            folded = folded_cell_snapshots(self.client, transaction, self.cells, folded_ids)
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('tick_owner') != owner or run.get('status') not in ACTIVE_RUN_STATES:
                return False
            totals = fold_cell_usage(folded, run_id, run, prices)
            transaction.update(ref, _respect_cancel(run, {**updates, **totals}))
            return True

        return in_transaction(self.db, save)

    def release_tick(self, run_id, owner):
        ref = self.runs.document(run_id)

        def release(transaction):
            run = ref.get(transaction=transaction).to_dict() or {}
            if run.get('tick_owner') == owner:
                transaction.update(ref, {'tick_owner': None, 'tick_lease_until': None})

        in_transaction(self.db, release)
