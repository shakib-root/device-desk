from dataclasses import dataclass


@dataclass(frozen=True)
class Member:
    member_id: str
    email: str
    display_name: str


@dataclass(frozen=True)
class Admin:
    member_id: str
    email: str
    display_name: str


@dataclass(frozen=True)
class SmokePrincipal:
    pass


Actor = Member | Admin | SmokePrincipal


def actor_for(
    member_id: str, email: str, display_name: str, admin_emails: frozenset[str]
) -> Member | Admin:
    if email.strip().casefold() in {entry.strip().casefold() for entry in admin_emails}:
        return Admin(member_id=member_id, email=email, display_name=display_name)
    return Member(member_id=member_id, email=email, display_name=display_name)


def initials(display_name: str) -> str:
    words = display_name.split()
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][0].upper()
    return (words[0][0] + words[-1][0]).upper()
