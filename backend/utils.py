from threading import Lock
from time import monotonic

sessions = {}
lock = Lock()

def store_session(key):
    with lock:
        now = monotonic()
        for old in list(sessions):
            if sessions[old]["expires"] <= now:
                del sessions[old]
        sessions[key] = {"expires": now + 86400, "history": [], "lock": Lock()}

def get_session(key):
    with lock:
        record = sessions.get(key)
        if record and record["expires"] > monotonic():
            return record
        sessions.pop(key, None)
        return None
