import pytest

from devicedesk.identity import Admin, Member, SmokePrincipal, actor_for, initials

ADMINS = frozenset({"boss@example.test"})


def test_a_member_whose_email_is_not_on_the_admin_list_is_a_member() -> None:
    actor = actor_for("oid-1", "rk@example.test", "Rafi Karim", ADMINS)

    assert actor == Member(member_id="oid-1", email="rk@example.test", display_name="Rafi Karim")


@pytest.mark.parametrize("email", ["boss@example.test", "Boss@Example.TEST", " BOSS@example.test "])
def test_admin_status_matches_the_admin_list_in_any_letter_case(email: str) -> None:
    actor = actor_for("oid-2", email, "The Boss", ADMINS)

    assert isinstance(actor, Admin)
    assert actor.member_id == "oid-2"


def test_the_smoke_principal_is_its_own_kind_of_actor() -> None:
    assert SmokePrincipal() == SmokePrincipal()
    assert not isinstance(SmokePrincipal(), Member | Admin)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Rafi Karim", "RK"),
        ("rafi", "R"),
        ("Md. Shakib Uz Zaman", "MZ"),
        ("  ", "?"),
        ("", "?"),
    ],
)
def test_initials_come_from_the_first_and_last_word_of_the_name(name: str, expected: str) -> None:
    assert initials(name) == expected
