from dataclasses import dataclass

DEFAULT_MEMBER_EMAIL = "member@devicedesk.test"


@dataclass(frozen=True, slots=True)
class Member:
    id: str
    email: str
    name: str


@dataclass(frozen=True, slots=True)
class Admin:
    id: str
    email: str
    name: str


@dataclass(frozen=True, slots=True)
class SmokePrincipal:
    pass


type Actor = Member | Admin | SmokePrincipal


def actor_for(
    member_id: str, email: str, name: str, admin_emails: tuple[str, ...]
) -> Member | Admin:
    normalised = email.strip().lower()
    if normalised in {admin.strip().lower() for admin in admin_emails}:
        return Admin(id=member_id, email=normalised, name=name)
    return Member(id=member_id, email=normalised, name=name)


def actor_for_test_login(who: str, admin_emails: tuple[str, ...]) -> Member | Admin | None:
    wanted = who.strip().lower()
    if wanted == "member":
        email = DEFAULT_MEMBER_EMAIL
    elif wanted == "admin":
        if not admin_emails:
            return None
        email = admin_emails[0].strip().lower()
    elif _looks_like_email(wanted):
        email = wanted
    else:
        return None
    return actor_for(f"test-login:{email}", email, email.split("@")[0], admin_emails)


def _looks_like_email(text: str) -> bool:
    local, separator, domain = text.partition("@")
    return bool(local) and separator == "@" and "." in domain and " " not in text
