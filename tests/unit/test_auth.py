import json

import pytest
from sqlalchemy import select

from nexo.services.auth import UserError, authenticate, create_user
from nexo.storage.global_models import AuditEvent


@pytest.fixture
def gdb(app):
    with app.extensions["nexo"].global_store.session() as session:
        yield session


def test_short_password_is_rejected_by_default(gdb):
    with pytest.raises(UserError, match="12 caracteres"):
        create_user(gdb, "corto", "abcd")


def test_short_password_allowed_only_with_explicit_flag_and_audited(gdb):
    user = create_user(gdb, "admin", "abcd", allow_weak_password=True)
    gdb.commit()
    assert authenticate(gdb, "admin", "abcd").id == user.id
    event = gdb.scalars(select(AuditEvent).where(AuditEvent.action == "user_create")).one()
    assert json.loads(event.detail_json) == {"weak_password": True}


def test_empty_password_is_never_allowed(gdb):
    with pytest.raises(UserError):
        create_user(gdb, "vacio", "", allow_weak_password=True)
