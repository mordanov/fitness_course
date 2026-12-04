from copy import deepcopy

import pytest

from fitstars.privacy_migration import migrate


OWNER = {"ID": "owner"}
OWNER_GRANT = {"Grantee": {"Type": "CanonicalUser", "ID": "owner"}, "Permission": "FULL_CONTROL"}
PUBLIC = {
    "Grantee": {"Type": "Group", "URI": "http://acs.amazonaws.com/groups/global/AllUsers"},
    "Permission": "READ",
}


class Storage:
    def __init__(self):
        self.acls = {"one": [OWNER_GRANT, PUBLIC], "two": [OWNER_GRANT], None: [OWNER_GRANT, PUBLIC]}
        self.versioning = {}

    def get_bucket_versioning(self, **kwargs):
        assert kwargs["Bucket"] == "fitstars"
        return self.versioning

    def get_bucket_policy_status(self, **kwargs):
        return {"PolicyStatus": {"IsPublic": False}}

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, **kwargs):
        assert kwargs["Bucket"] == "fitstars"
        return [{"Contents": [{"Key": "one"}]}, {"Contents": [{"Key": "two"}]}]

    def get_object_acl(self, *, Bucket, Key):
        assert Bucket == "fitstars"
        return {"Owner": OWNER, "Grants": self.acls[Key]}

    def get_bucket_acl(self, *, Bucket):
        return self.get_object_acl(Bucket=Bucket, Key=None)

    def put_object_acl(self, *, Bucket, Key, AccessControlPolicy):
        assert Bucket == "fitstars"
        assert AccessControlPolicy["Owner"] == OWNER
        self.acls[Key] = AccessControlPolicy["Grants"]

    def put_bucket_acl(self, *, Bucket, AccessControlPolicy):
        self.put_object_acl(Bucket=Bucket, Key=None, AccessControlPolicy=AccessControlPolicy)


def test_dry_run_changes_nothing_and_apply_preserves_nonpublic_grants():
    store = Storage()
    initial = deepcopy(store.acls)
    assert migrate(store, "fitstars", apply=False) == (2, 1, True)
    assert store.acls == initial
    assert migrate(store, "fitstars", apply=True) == (2, 1, True)
    assert all(acl == [OWNER_GRANT] for acl in store.acls.values())
    assert migrate(store, "fitstars", apply=True) == (2, 0, False)


def test_versioned_bucket_is_not_migrated():
    store = Storage()
    store.versioning = {"Status": "Suspended"}
    before = deepcopy(store.acls)
    with pytest.raises(RuntimeError, match="version"):
        migrate(store, "fitstars", apply=True)
    assert store.acls == before
