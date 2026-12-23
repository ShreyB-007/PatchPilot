import pytest
from unittest.mock import patch

from patchpilot.github.cache import TTLCache


def test_cache_returns_none_for_missing_key():
    cache = TTLCache()

    assert cache.get("missing_key") is None


def test_cache_returns_stored_value():
    cache = TTLCache()
    value = {"issue": 100}
    cache.set("pallets/flask/100", value)

    assert cache.get("pallets/flask/100") is value


def test_cache_expires_after_ttl():
    cache = TTLCache(ttl=1)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("pallets/flask/100", {"issue": 100})

        mock_time.return_value = 102

        assert cache.get("pallets/flask/100") is None


def test_cache_removes_expired_entry():
    cache = TTLCache(ttl=1)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("pallets/flask/100", {"issue": 100})

        mock_time.return_value = 102

        cache.get("pallets/flask/100")

        assert "pallets/flask/100" not in cache._cache


def test_cache_deletes_existing_entry():
    cache = TTLCache()

    cache.set("issue_100", {"issue": 100})
    cache.delete("issue_100")

    assert cache.get("issue_100") is None


def test_cache_deletes_missing_entry_without_error():
    cache = TTLCache()

    cache.delete("missing_key")


def test_cache_clears_all_entries():
    cache = TTLCache()

    cache.set("issue_100", {"issue": 100})
    cache.set("issue_200", {"issue": 200})

    cache.clear()

    assert cache.get("issue_100") is None
    assert cache.get("issue_200") is None


def test_cache_evicts_least_recently_used_entry():
    cache = TTLCache(maxsize=2)

    cache.set("issue_100", "A")
    cache.set("issue_200", "B")
    cache.set("issue_300", "C")

    assert cache.get("issue_100") is None
    assert cache.get("issue_200") == "B"
    assert cache.get("issue_300") == "C"


def test_cache_access_updates_lru_position():
    cache = TTLCache(maxsize=2)

    cache.set("issue_100", "A")
    cache.set("issue_200", "B")

    cache.get("issue_100")
    cache.set("issue_300", "C")

    assert cache.get("issue_100") == "A"
    assert cache.get("issue_200") is None


def test_cache_update_refreshes_lru_position():
    cache = TTLCache(maxsize=2)

    cache.set("issue_100", "A")
    cache.set("issue_200", "B")

    cache.set("issue_100", "Updated A")
    cache.set("issue_300", "C")

    assert cache.get("issue_100") == "Updated A"
    assert cache.get("issue_200") is None


def test_cache_removes_expired_entries_on_set():
    cache = TTLCache(ttl=1, maxsize=3)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("issue_100", "A")
        cache.set("issue_200", "B")

        mock_time.return_value = 102

        cache.set("issue_300", "C")

        assert "issue_100" not in cache._cache
        assert "issue_200" not in cache._cache
        assert cache.get("issue_300") == "C"


def test_cache_removes_expired_entries_before_lru_eviction():
    cache = TTLCache(ttl=1, maxsize=3)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("issue_100", "A")

        mock_time.return_value = 102

        cache.set("issue_200", "B")
        cache.set("issue_300", "C")
        cache.set("issue_400", "D")

        assert cache.get("issue_100") is None
        assert cache.get("issue_200") == "B"
        assert cache.get("issue_300") == "C"
        assert cache.get("issue_400") == "D"


def test_ttl_validates_integer_input():
    cache = TTLCache(ttl=300)

    assert cache.ttl == 300


def test_ttl_validates_float_input():
    cache = TTLCache(ttl=2.5)

    assert cache.ttl == 2.5


def test_ttl_invalidates_zero_input():
    with pytest.raises(ValueError, match="ttl must be greater than 0"):
        cache = TTLCache(ttl=0)


def test_ttl_invalidates_negative_input():
    with pytest.raises(ValueError, match="ttl must be greater than 0"):
        cache = TTLCache(ttl=-10)


def test_ttl_invalidates_string_input():
    with pytest.raises(TypeError, match="ttl must be an integer or float"):
        cache = TTLCache(ttl="300") # type: ignore[arg-type]


def test_ttl_invalidates_boolean_input():
    with pytest.raises(TypeError, match="ttl must be an integer or float"):
        cache = TTLCache(ttl=True)


def test_cache_entry_is_valid_before_expiration():
    cache = TTLCache(ttl=10)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("issue_100", "A")

        # Expiration timestamp is 110.
        mock_time.return_value = 109.999

        assert cache.get("issue_100") == "A"


def test_cache_entry_expires_at_exact_boundary():
    cache = TTLCache(ttl=10)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("issue_100", "A")

        # Exactly at the expiration timestamp.
        mock_time.return_value = 110

        assert cache.get("issue_100") is None


def test_cache_removes_entry_at_exact_expiration_boundary():
    cache = TTLCache(ttl=10)

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        cache.set("issue_100", "A")

        mock_time.return_value = 110

        cache.set("issue_200", "B")

        assert "issue_100" not in cache._cache
        assert cache.get("issue_200") == "B"