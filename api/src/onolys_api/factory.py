"""Build the storage seams (Repo, BlobStore) from Settings."""

import os
from pathlib import Path

from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS
from onolys_api.email.rate import RateStore
from onolys_api.repo.base import Repo
from onolys_api.storage.base import BlobStore
from onolys_api.storage.local import LocalBlobStore


def build_blobs(settings: Settings) -> BlobStore:
    """Local/test: LocalBlobStore (dir from FAKE_BLOB_DIR, else a temp dir). Cloud: GCS."""
    if settings.env in LOCAL_ENVS and not settings.audio_bucket:
        root = os.environ.get("FAKE_BLOB_DIR")
        base = os.environ.get("FAKE_BLOB_BASE_URL")  # where clients reach the local signed URLs
        kw = {"base_url": base} if base else {}
        return LocalBlobStore(root=None if not root else Path(root), **kw)
    from google.cloud import storage

    from onolys_api.storage.gcs import GcsBlobStore

    client = storage.Client(project=settings.gcp_project or None)
    signer = os.environ.get("BLOB_SIGNER_EMAIL") or None  # IAM signBlob on Cloud Run
    return GcsBlobStore(client, settings.audio_bucket, signer_email=signer)


def build_db(settings: Settings, blobs: BlobStore | None = None):
    """Build the shared database handle using explicit settings and clients."""
    from onolys_api.data.store import Db
    from onolys_api.repo.firestore import make_firestore_client

    return Db(
        make_firestore_client(settings), blobs if blobs is not None else build_blobs(settings)
    )


def build_repo(settings: Settings, blobs: BlobStore) -> Repo:
    """Build the one repository implementation, using the emulator when configured."""
    from onolys_api.repo.firestore import FirestoreRepo

    return FirestoreRepo(build_db(settings, blobs))


def build_email_rate_store(settings: Settings) -> RateStore:
    """Use Firestore, including its emulator when configured, in every environment."""
    from onolys_api.email.rate import FirestoreRateStore
    from onolys_api.repo.firestore import make_firestore_client

    return FirestoreRateStore(make_firestore_client(settings))
