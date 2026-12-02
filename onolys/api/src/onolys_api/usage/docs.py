"""Usage document (`usage/{uid}/days/{date}`) and its named operation."""



from onolys_api.data.docs import optional_doc
from onolys_api.data.models import Doc
from onolys_api.data.store import (
    Db,
)
from onolys_api.utils import paths


class UsageDoc(Doc):
    uid: str = ""
    date: str = ""
    runs: int = 0  # eval count (the stored field name)
    interviews: int = 0  # absent until the first interview of the day (eval writes create the doc)
    interview_refunds: int = 0  # short-interview refunds given this day (capped)


def get_usage(db: Db, uid: str, date: str) -> UsageDoc:
    return optional_doc(db, paths.usage(uid, date), UsageDoc, uid) or UsageDoc(uid=uid, date=date)
