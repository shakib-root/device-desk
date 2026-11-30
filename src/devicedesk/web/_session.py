from collections.abc import Mapping, MutableMapping
from urllib.parse import quote

from devicedesk.identity import Admin, Member, actor_for


def signed_in_actor(
    session: Mapping[str, object], admin_emails: tuple[str, ...]
) -> Member | Admin | None:
    member_id = session.get("id")
    email = session.get("email")
    name = session.get("name")
    if not isinstance(member_id, str) or not isinstance(email, str) or not isinstance(name, str):
        return None
    return actor_for(member_id, email, name, admin_emails)


def sign_in(session: MutableMapping[str, object], actor: Member | Admin) -> None:
    session.clear()
    session["id"] = actor.id
    session["email"] = actor.email
    session["name"] = actor.name


def sign_out(session: MutableMapping[str, object]) -> None:
    session.clear()


def local_path_or_home(candidate: str) -> str:
    if candidate.startswith("/") and not candidate.startswith("//") and "\\" not in candidate:
        return candidate
    return "/"


def sign_in_address(path_and_query: str) -> str:
    return f"/login?next={quote(path_and_query, safe='/')}"
