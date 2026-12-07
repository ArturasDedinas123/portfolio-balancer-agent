"""Send-rate and session-quota rules, as pure functions.

Extracted from `app.py` so two frontends cannot disagree about the thresholds or the wording.
The caller supplies the counters; this module has no opinion about where they are stored.

**What these are honestly worth.** In Streamlit both counters live in `st.session_state`, so
a page reload resets them — a review of v1 said so directly, and asked for the quota to
move outside client-resettable state. Moving them server-side and keying on a thread id is
*no stronger*, because a client can mint a fresh thread. Real enforcement needs a key the
client does not choose, which means authentication. Until then these are a courtesy brake
against accidental runaway use, not a control, and the docs should say so rather than imply
an enforcement that is not there.
"""

from __future__ import annotations

#: Minimum gap between messages from one session.
RATE_LIMIT_SECONDS = 3

#: Messages allowed per session before a new chat is required.
MAX_MESSAGES_PER_SESSION = 50


def send_block_reason(count: int, last_ts: float, now: float) -> str | None:
    """Why this send should be refused, or None to allow it.

    The quota is checked before the rate limit: a user who has exhausted the session should
    be told that, not asked to wait three seconds for a message that will be refused anyway.
    """
    if count >= MAX_MESSAGES_PER_SESSION:
        return "Message limit for this session reached. Start a new chat from the sidebar."
    if now - last_ts < RATE_LIMIT_SECONDS:
        return "You're sending messages quickly — please wait a moment and try again."
    return None
