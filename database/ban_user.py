"""MongoDB 'ban_user' collection: banned users only, kept apart from the normal 'user_info' list.
An in-memory cache makes the per-update 'is this user banned?' check instant."""
import logging
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

from database import user_info

log = logging.getLogger(__name__)
_col = None
_cache: dict = {}  # user_id -> reason


async def init() -> None:
    global _col
    db = user_info.get_db()
    if db is None:
        log.warning("Database not connected: ban system is disabled.")
        return
    _col = db["ban_user"]
    await _col.create_index("user_id", unique=True)
    _cache.clear()
    async for doc in _col.find({}, {"user_id": 1, "reason": 1}):
        _cache[doc["user_id"]] = doc.get("reason") or ""
    log.info("Ban list loaded (%d banned).", len(_cache))


def ready() -> bool:
    return _col is not None


def is_banned(user_id: int) -> bool:
    return user_id in _cache


def reason_of(user_id: int) -> str:
    return _cache.get(user_id, "")


async def get(user_id: int):
    return await _col.find_one({"user_id": user_id})


async def ban(user_id: int, reason: str, by: int, info: dict = None) -> bool:
    """Store the ban. Returns False if the user was already banned."""
    info = info or {}
    doc = {
        "user_id": user_id,
        **{k: info.get(k) for k in ("first_name", "last_name", "username", "language_code", "is_premium")},
        "reason": reason,
        "banned_by": by,
        "banned_at": datetime.now(timezone.utc),
    }
    try:
        await _col.insert_one(doc)
    except DuplicateKeyError:
        _cache.setdefault(user_id, reason)
        return False
    _cache[user_id] = reason
    return True


async def unban(user_id: int) -> bool:
    """Remove the ban. Returns False if the user was not banned."""
    res = await _col.delete_one({"user_id": user_id})
    _cache.pop(user_id, None)
    return res.deleted_count > 0


async def count() -> int:
    return await _col.count_documents({})


async def list_banned(skip: int, limit: int) -> list:
    return await _col.find({}).sort("banned_at", -1).skip(skip).limit(limit).to_list(length=limit)
