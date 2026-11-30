from devicedesk.identity import Admin, Member, actor_for, actor_for_test_login

ADMINS = ("Boss@Example.com", "second@example.com")


def test_email_on_the_admin_list_makes_an_admin() -> None:
    actor = actor_for("oid-1", "boss@example.com", "The Boss", ADMINS)
    assert actor == Admin(id="oid-1", email="boss@example.com", name="The Boss")


def test_admin_list_matches_in_any_letter_case() -> None:
    actor = actor_for("oid-1", "SECOND@EXAMPLE.COM", "Second", ADMINS)
    assert isinstance(actor, Admin)


def test_email_off_the_admin_list_makes_a_member() -> None:
    actor = actor_for("oid-2", "rk@example.com", "R K", ADMINS)
    assert actor == Member(id="oid-2", email="rk@example.com", name="R K")


def test_member_identity_is_the_object_id_not_the_email() -> None:
    before = actor_for("oid-2", "old@example.com", "R K", ADMINS)
    after = actor_for("oid-2", "new@example.com", "R K", ADMINS)
    assert before.id == after.id


def test_test_login_as_member_signs_in_a_member() -> None:
    actor = actor_for_test_login("member", ADMINS)
    assert isinstance(actor, Member)


def test_test_login_as_admin_signs_in_the_first_configured_admin() -> None:
    actor = actor_for_test_login("admin", ADMINS)
    assert isinstance(actor, Admin)
    assert actor.email == "boss@example.com"


def test_test_login_as_admin_needs_a_configured_admin() -> None:
    assert actor_for_test_login("admin", ()) is None


def test_test_login_as_an_email_takes_admin_status_from_the_admin_list() -> None:
    assert isinstance(actor_for_test_login("second@example.com", ADMINS), Admin)
    assert isinstance(actor_for_test_login("someone@example.com", ADMINS), Member)


def test_test_login_for_the_same_email_is_the_same_member() -> None:
    first = actor_for_test_login("Someone@Example.com", ADMINS)
    second = actor_for_test_login("someone@example.com", ADMINS)
    assert first is not None
    assert second is not None
    assert first.id == second.id


def test_test_login_refuses_something_that_is_not_an_email() -> None:
    assert actor_for_test_login("not an email", ADMINS) is None
