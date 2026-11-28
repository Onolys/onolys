"""Firestore transaction execution shared by all data callers."""

from collections.abc import Callable

from google.api_core.exceptions import Aborted
from google.api_core.retry import Retry
from google.cloud import firestore

from onolys_api.constants import FIRESTORE_TRANSACTION_ATTEMPTS


def _transaction_aborted(error: Exception) -> bool:
    # The SDK wraps an exhausted commit's final Aborted in ValueError.
    return isinstance(error, Aborted) or (
        isinstance(error, ValueError) and isinstance(error.__cause__, Aborted)
    )


def in_transaction[T](client: firestore.Client, fn: Callable[[firestore.Transaction], T]) -> T:
    """Commit the callback atomically, using the SDK's contention retries.

    Firestore retries aborted commits on the same transaction. An abort during begin or
    read, or an exhausted commit whose cause is Aborted, needs a fresh transaction,
    retried by google-api-core. Application errors propagate after the SDK rolls back.
    """
    @Retry(predicate=_transaction_aborted)
    def run() -> T:
        return firestore.transactional(fn)(
            client.transaction(max_attempts=FIRESTORE_TRANSACTION_ATTEMPTS)
        )

    return run()
