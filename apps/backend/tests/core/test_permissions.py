from __future__ import annotations

import re

import pytest

from app.core.deps import require_permission
from app.core.permissions import (
    CATALOG,
    PORTAL_FEATURES,
    all_permission_keys,
    is_valid_permission,
    iter_resources,
)

_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def test_catalog_keys_are_clean_and_unique() -> None:
    resources = [r.key for _, r in iter_resources()]
    assert len(resources) == len(set(resources))
    assert all(_KEY.match(k) for k in resources)
    assert all(_KEY.match(m.key) for m in CATALOG)
    assert len({f.key for f in PORTAL_FEATURES}) == len(PORTAL_FEATURES)


def test_every_resource_has_view() -> None:
    assert all(any(a.value == "view" for a in r.actions) for _, r in iter_resources())


def test_known_keys() -> None:
    keys = all_permission_keys()
    for key in ("student:view", "role:edit", "audit_log:view", "collect_fees:add", "file:add"):
        assert key in keys
    assert is_valid_permission("student", "delete")
    assert not is_valid_permission("audit_log", "delete")
    assert not is_valid_permission("student", "approve")


def test_require_permission_fails_fast_on_typos() -> None:
    with pytest.raises(RuntimeError, match="Unknown permission"):
        require_permission("studnet", "view")
