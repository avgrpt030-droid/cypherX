from contextvars import ContextVar
settings = ContextVar('recovery_settings', default={})
def get(key, default):
    return settings.get().get(key, default)
