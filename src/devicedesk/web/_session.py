from urllib.parse import quote

from starlette.requests import Request

from devicedesk.identity import Admin, Member, actor_for

MEMBER_ID = "member_id"
EMAIL = "email"
DISPLAY_NAME = "display_name"
MEMBER_EMAIL = "member@example.test"


class LoginRequiredError(Exception):
    def __init__(self, next_path: str) -> None:
        super().__init__(next_path)
        self.next_path = next_path


class BadRequestError(Exception):
    pass


def safe_next(target: str | None) -> str:
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


def login_url(next_path: str) -> str:
    return f"/login?next={quote(next_path, safe='')}"


def current_path(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


def sign_in(request: Request, member_id: str, email: str, display_name: str) -> None:
    request.session.clear()
    request.session[MEMBER_ID] = member_id
    request.session[EMAIL] = email
    request.session[DISPLAY_NAME] = display_name


def sign_out(request: Request) -> None:
    request.session.clear()


def signed_in_actor(request: Request, admin_emails: frozenset[str]) -> Member | Admin | None:
    member_id = request.session.get(MEMBER_ID)
    email = request.session.get(EMAIL)
    display_name = request.session.get(DISPLAY_NAME)
    if not (
        isinstance(member_id, str) and isinstance(email, str) and isinstance(display_name, str)
    ):
        return None
    return actor_for(member_id, email, display_name, admin_emails)


def identity_for_test_login(requested: str, admin_emails: frozenset[str]) -> tuple[str, str, str]:
    value = requested.strip()
    if value == "member":
        email = MEMBER_EMAIL
    elif value == "admin":
        if not admin_emails:
            raise BadRequestError(
                "No admin is configured. Set DEVICEDESK_ADMIN_EMAILS, or sign in as an email."
            )
        email = sorted(admin_emails)[0]
    elif "@" in value:
        email = value
    else:
        raise BadRequestError("Use as=member, as=admin or as=<email address>.")
    local = email.split("@")[0].replace(".", " ").replace("_", " ")
    return f"test:{email.casefold()}", email, local.title()
