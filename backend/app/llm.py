"""Shared ILMU API access: one AsyncOpenAI client, a concurrency semaphore,
and an in-memory daily LLM-call cap for credit protection (hardening skill §4–5)."""
import asyncio
import datetime as dt

from openai import AsyncOpenAI

from .config import get_settings
from .errors import LLMCallCapExceededError

_client: AsyncOpenAI | None = None
_semaphore: asyncio.Semaphore | None = None

# Daily call-cap counter (in-memory, resets on restart — acceptable for one instance)
_cap_date: dt.date | None = None
_cap_count: int = 0


def get_ilmu_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        s = get_settings()
        _client = AsyncOpenAI(
            api_key=s.ilmu_api_key,
            base_url=s.ilmu_base_url,
            timeout=60,
            max_retries=3,
        )
    return _client


def get_ilmu_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(get_settings().ilmu_max_concurrency)
    return _semaphore


async def acquire_llm_slot() -> None:
    """Reserve a daily-cap slot, then acquire the concurrency semaphore.
    Callers must run inside the returned context (i.e. `with get_ilmu_semaphore():`).
    Raise LLMCallCapExceededError when the daily cap is reached."""
    global _cap_date, _cap_count
    s = get_settings()
    today = dt.date.today()
    if _cap_date != today:
        _cap_date = today
        _cap_count = 0
    if _cap_count >= s.daily_llm_call_cap:
        raise LLMCallCapExceededError(
            "Daily LLM call limit reached. Please try again tomorrow."
        )
    _cap_count += 1
    await get_ilmu_semaphore().acquire()


def release_llm_slot() -> None:
    get_ilmu_semaphore().release()


def llm_calls_today() -> int:
    if _cap_date != dt.date.today():
        return 0
    return _cap_count
