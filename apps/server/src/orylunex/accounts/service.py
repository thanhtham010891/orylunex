"""People sign in, change their password, and join by a link; an admin manages them.
Passwords are checked and hashed outside every transaction, as each takes a fraction of a second; what they were checked
against is read again inside the one that writes."""

from datetime import datetime

from orylunex.accounts.models import (
    DEFAULT_COST,
    INVITE_LASTS,
    LINKS_KEPT,
    RESET_LASTS,
    SESSION_LASTS,
    Link,
    LinkKind,
    PasswordCost,
    Session,
    SignedIn,
    check_password_rules,
)
from orylunex.accounts.passwords import (
    cost_of,
    digest,
    hash_password,
    new_secret,
    unknown_password,
    verify_password,
)
from orylunex.accounts.repository import PURGE_BATCH, AccountRepository
from orylunex.actors.models import Access, Actor, ActorKind, clean_name
from orylunex.actors.repository import ActorRepository
from orylunex.actors.service import MAX_ACTORS, ActorNameTakenError
from orylunex.core.acting import current
from orylunex.core.clock import Clock, utcnow
from orylunex.core.errors import ConflictError, ForbiddenError, InvalidError, NotFoundError, UnauthorizedError
from orylunex.core.patch import changed_by_someone, expect_version
from orylunex.core.repository import dt_required, unit_of_work

NO_SESSION = ("", "")  # the cookie and the key a browser held, when it held none


class SignInFailedError(UnauthorizedError):
    """A wrong password, an unknown name, an agent's name, a disabled person: the message does not say which."""

    code = "sign_in_failed"

    def __init__(self) -> None:
        super().__init__("The name or the password is wrong.")


class WrongPasswordError(ConflictError):
    code = "wrong_password"


class AlreadySetUpError(ConflictError):
    code = "already_set_up"


class LinkGoneError(ConflictError):
    """The link was used, withdrawn, expired, or its maker is no longer an active admin: it does not say which."""

    code = "link_gone"

    def __init__(self) -> None:
        super().__init__("This link no longer works: ask for a new one.")


class AdminOnlyError(ForbiddenError):
    code = "admin_only"

    def __init__(self) -> None:
        super().__init__("Only an admin can do this.")


class LastAdminError(ConflictError):
    code = "last_admin"


class AccountService:
    def __init__(
        self,
        accounts: AccountRepository,
        actors: ActorRepository,
        clock: Clock = utcnow,
        cost: PasswordCost = DEFAULT_COST,
    ):
        self._accounts = accounts
        self._actors = actors
        self._unit = accounts.atomic
        self._clock = clock
        self._cost = cost
        self._nobody = unknown_password(cost)
        self._set_up = False  # whether a password exists: once true, it stays true

    # ---------------- what the gate asks ----------------

    def cookie_name(self) -> str:
        """The name of this database's cookie; it never changes."""
        return self._accounts.cookie_name()

    def is_set_up(self) -> bool:
        """Whether a person has a password. Asked of the database until one does, so that a setup made by the command
        line in another process holds at the next request."""
        if not self._set_up:
            self._set_up = self._accounts.any_password()
        return self._set_up

    def session(self, token: str, key: str) -> Session | None:
        """The open session of a cookie and a sign-in key, both needed."""
        token_hash = digest(token)
        row = self._accounts.session(token_hash, digest(key), self._clock())
        if row is None:
            return None
        person = Actor(
            id=row["id"],
            name=row["name"],
            kind=ActorKind(row["kind"]),
            created_at=dt_required(row["created_at"]),
            version=row["version"],
            access=Access(row["access"]),
        )
        return Session(person, token_hash, dt_required(row["expires_at"]))

    # ---------------- signing in and out ----------------

    def sign_in(self, name: str, password: str, held: tuple[str, str] = NO_SESSION) -> SignedIn:
        """A new session of the person; the one the browser `held` may end (_end_held). Every refusal runs one full
        password check."""
        found = self._actors.by_name(name.strip())
        stored = self._accounts.password_hash(found.id) if found is not None else None
        matches = verify_password(password, stored or self._nobody)
        if found is None or stored is None or not matches:
            raise SignInFailedError
        newer = hash_password(password, self._cost) if cost_of(stored) != self._cost else None
        with self._unit():
            if self._accounts.password_hash(found.id) != stored:  # changed, or the person disabled, meanwhile
                raise SignInFailedError
            if newer is not None:
                self._accounts.set_password_hash(found.id, newer, self._clock())
            self._end_held(held, found.id)
            return self._new_session(found.id)

    def _end_held(self, held: tuple[str, str], person_id: int) -> None:
        """Ends the session whose cookie and key the browser held, as nobody could sign it out once they are replaced:
        whoever's it is when both are its own, as for signing out; with the cookie alone, only this person's, or
        holding someone's cookie would be enough to sign them out."""
        token, key = held
        if token:
            session = self.session(token, key)
            self._accounts.end_session(digest(token), session.person.id if session else person_id)

    def _new_session(self, person_id: int) -> SignedIn:
        token, key, now = new_secret(), new_secret(), self._clock()
        expires_at = now + SESSION_LASTS
        self._accounts.add_session(digest(token), digest(key), person_id, now, expires_at)
        return SignedIn(self.person(person_id), token, key, expires_at)

    def sign_out(self, session: Session) -> None:
        self._accounts.end_session(session.token_hash, session.person.id)

    def change_password(self, session: Session, current: str, new: str) -> None:
        """The person's own, by giving the current one: their other sessions end, this one stays."""
        person = session.person
        check_password_rules(new, person.name)
        stored = self._accounts.password_hash(person.id)
        if not verify_password(current, stored or self._nobody):
            raise WrongPasswordError("The current password is wrong.")
        hashed = hash_password(new, self._cost)
        with self._unit():
            if self._accounts.password_hash(person.id) != stored:
                raise WrongPasswordError("The current password is wrong.")
            self._save_password(person.id, hashed, keep=session.token_hash)

    def _save_password(self, person_id: int, hashed: str, keep: str | None = None) -> None:
        now = self._clock()
        self._accounts.set_password_hash(person_id, hashed, now)
        self._accounts.end_sessions_of(person_id, but=keep)
        self._accounts.withdraw_links_of(person_id, now)

    # ---------------- the command line (accounts/cli.py) ----------------

    def first_admin(self) -> Actor:
        """The person a new database has: the admin at setup."""
        person_id = self._actors.first_admin_id()
        if person_id is None:
            raise NotFoundError("This database has no person")
        return self.person(person_id)

    def check_not_set_up(self) -> None:
        if self.is_set_up():
            raise AlreadySetUpError(
                "Orylunex has an admin already. To set a new password: orylunex account password NAME"
            )

    def setup(self, name: str, password: str) -> Actor:
        """Turns the database's person into the admin, with this name and password. Refused once a person has one."""
        self.check_not_set_up()
        name = clean_name(name)
        check_password_rules(password, name)
        hashed = hash_password(password, self._cost)
        with self._unit():
            self._set_up = False
            self.check_not_set_up()
            person = self.first_admin()
            self._change(person, name, Access.ADMIN, disabled=False)
            self._save_password(person.id, hashed)
            return self.person(person.id)

    def person_named(self, name: str) -> Actor:
        found = self._actors.by_name(name.strip())
        if found is None or found.kind != ActorKind.HUMAN:
            raise NotFoundError(f"No person is named {name.strip()}")
        return found

    def set_password(self, name: str, password: str) -> Actor:
        """A person's new password, set by whoever runs the command line: every session of theirs ends."""
        person = self.person_named(name)
        check_password_rules(password, person.name)
        hashed = hash_password(password, self._cost)
        with self._unit():
            self._save_password(person.id, hashed)
            return self.person(person.id)

    @unit_of_work
    def make_admin(self, name: str) -> Actor:
        """Enables a person and makes them an admin."""
        person = self.person_named(name)
        return self._change(person, person.name, Access.ADMIN, disabled=False)

    # ---------------- people ----------------

    def person(self, person_id: int) -> Actor:
        found = self._actors.get(person_id)
        if found is None or found.kind != ActorKind.HUMAN:
            raise NotFoundError(f"Person {person_id} not found")
        return found

    @unit_of_work
    def update_person(
        self,
        person_id: int,
        expected_version: int,
        *,
        name: str | None = None,
        access: Access | None = None,
        disabled: bool | None = None,
    ) -> Actor:
        """Renames a person, changes their access, disables or enables them. The last active admin stays one: checked
        in the transaction that writes, and writes are serialized. So is that whoever does it is still an admin, or one
        demoted at that moment could undo it; the command line acts as nobody."""
        acting = current()
        if acting is not None and acting.actor is not None:
            self._check_admin(acting.actor["id"])
        person = self.person(person_id)
        expect_version(person, expected_version, person.name)
        return self._change(
            person,
            person.name if name is None else clean_name(name),
            access or person.access or Access.MEMBER,
            (person.disabled_at is not None) if disabled is None else disabled,
        )

    def _check_admin(self, person_id: int) -> None:
        person = self.person(person_id)
        if person.access != Access.ADMIN or person.disabled_at is not None:
            raise AdminOnlyError

    def _change(self, person: Actor, name: str, access: Access, disabled: bool) -> Actor:
        was_disabled = person.disabled_at is not None
        if (name, access, disabled) == (person.name, person.access, was_disabled):
            return person
        self._check_name_free(name, person.id)
        stays_admin = access == Access.ADMIN and not disabled
        if (
            person.access == Access.ADMIN
            and not was_disabled
            and not stays_admin
            and not self._accounts.other_active_admins(person.id)
        ):
            raise LastAdminError(
                f"{person.name} is the last active admin: make another person admin first.", name=person.name
            )
        now = self._clock()
        disabled_at = (person.disabled_at or now) if disabled else None
        if not self._accounts.update_person(person.id, person.version, name, access, disabled_at):
            raise changed_by_someone(person.name, self.person(person.id))
        if disabled and not was_disabled:
            self._accounts.end_sessions_of(person.id)
        if (disabled and not was_disabled) or access != person.access:
            # A reset link is for an active member: one made before stays ended, whatever comes after.
            self._accounts.withdraw_links_of(person.id, now)
        if person.access == Access.ADMIN and not was_disabled and not stays_admin:
            self._accounts.withdraw_links_made_by(person.id, now)
        return self.person(person.id)

    def _check_name_free(self, name: str, person_id: int | None = None) -> None:
        taken = self._actors.by_name(name)
        if taken is not None and taken.id != person_id:
            raise ActorNameTakenError(f"'{name}' is already taken: choose another name.", name=name)

    # ---------------- links ----------------

    @unit_of_work
    def make_link(self, made_by: Actor, kind: LinkKind, person_id: int | None = None) -> tuple[Link, str]:
        """An invite link, or a reset link for a member who forgot their password; with its secret, given this once."""
        person = None
        if kind == LinkKind.RESET:
            if person_id is None:
                raise InvalidError("A reset link is for one person: give person_id")
            person = self.person(person_id)
            if person.access != Access.MEMBER or person.disabled_at is not None:
                raise InvalidError(
                    "A reset link is for an active member. An admin's password is set with: orylunex account password"
                )
        elif person_id is not None:
            raise InvalidError("An invite link is for a new person: leave person_id out")
        # The kind is in the secret, so that the page that opens the link asks for a name only when it needs one.
        secret, now = f"{kind.value}-{new_secret()}", self._clock()
        expires_at = now + (INVITE_LASTS if kind == LinkKind.INVITE else RESET_LASTS)
        link_id = self._accounts.add_link(
            digest(secret), kind, person.id if person else None, made_by.id, now, expires_at
        )
        return Link(link_id, kind, (person.id, person.name) if person else None, now, expires_at), secret

    def open_links(self) -> list[Link]:
        return self._accounts.open_links(self._clock())

    @unit_of_work
    def withdraw_link(self, link_id: int) -> None:
        if not self._accounts.withdraw_link(link_id, self._clock()):
            raise NotFoundError(f"Link {link_id} not found")

    def _open_link(self, secret_hash: str) -> Link:
        link = self._accounts.open_link(secret_hash, self._clock())
        if link is None:
            raise LinkGoneError
        return link

    def check_link(self, secret: str) -> None:
        """Whether a link still works, before its page asks for anything: LinkGoneError when not."""
        self._open_link(digest(secret))

    def join(self, secret: str, name: str | None, password: str, held: tuple[str, str] = NO_SESSION) -> SignedIn:
        """Opens a link: a new member with this name and password, or a new password for the person of a reset link,
        whose sessions end; signed in either way, and the session the browser `held` may end (_end_held). The link is
        checked before anything else, and again in the transaction that uses it: used twice at once, it makes one
        account."""
        secret_hash = digest(secret)
        link = self._open_link(secret_hash)
        if link.person is None:
            new_name = clean_name(name or "")
            self._check_name_free(new_name)
        else:
            new_name = link.person[1]
        check_password_rules(password, new_name)
        hashed = hash_password(password, self._cost)
        with self._unit():
            link = self._open_link(secret_hash)
            person_id = self._add_member(new_name) if link.person is None else link.person[0]
            self._accounts.use_link(link.id, self._clock())
            self._save_password(person_id, hashed)
            self._end_held(held, person_id)
            return self._new_session(person_id)

    def _add_member(self, name: str) -> int:
        self._check_name_free(name)
        if self._accounts.count_actors() >= MAX_ACTORS:
            raise InvalidError(f"There are already {MAX_ACTORS} actors")
        return self._accounts.add_member(name, self._clock())

    # ---------------- the scheduler ----------------

    def purge_expired(self) -> int:
        """Deletes the sessions past their end, and the links a week past theirs, a batch per transaction."""
        now: datetime = self._clock()
        purged = 0
        for purge, before in (
            (self._accounts.purge_sessions, now),
            (self._accounts.purge_links, now - LINKS_KEPT),
        ):
            deleted = PURGE_BATCH
            while deleted == PURGE_BATCH:
                deleted = purge(before)
                purged += deleted
        return purged
