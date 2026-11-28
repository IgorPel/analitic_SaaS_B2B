import hashlib
import json
from django.core.cache import cache

def _version_key(company_id) -> str:
    return f"analytics:ver:{company_id}"

def get_company_cache_version(company_id) -> int:
    key = _version_key(company_id)
    version = cache.get(key)
    if version is None:
        cache.add(key, 1, timeout=None)
        version = cache.get(key, 1)
    return version

def invalidate_company_cache(company_id) -> int:
    key = _version_key(company_id)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 2, timeout=None)
        return 2