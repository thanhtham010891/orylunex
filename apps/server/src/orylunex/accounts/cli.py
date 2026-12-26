"""`orylunex account`: sets up the admin, and recovers a lost password or a lost admin.
Whoever runs it already reaches the database file."""

import argparse
import getpass
import sys
from collections.abc import Callable

from orylunex.accounts.service import AccountService
from orylunex.core.errors import InvalidError

FROM_STDIN = "Read the password from one line of standard input, for scripts, instead of asking for it twice"


def add_account_commands(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    account = sub.add_parser("account", help="Set up the admin who signs in, or recover a password or an admin")
    commands = account.add_subparsers(dest="account_command", required=True)

    setup = commands.add_parser("setup", help="Give the admin a name and a password: needed once, before signing in")
    setup.add_argument("--name", help="The admin's name: one word, e.g. alice (default: asked for)")
    setup.add_argument("--password-stdin", action="store_true", help=FROM_STDIN)

    password = commands.add_parser("password", help="Set a person's new password, and sign them out everywhere")
    password.add_argument("name", help="The person's name")
    password.add_argument("--password-stdin", action="store_true", help=FROM_STDIN)

    admin = commands.add_parser("admin", help="Make a person an active admin: the way back when none is left")
    admin.add_argument("name", help="The person's name")


def read_password(from_stdin: bool) -> str:
    """Never from an argument, which other programs of the machine can read."""
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("The same password again: ") != first:
        raise InvalidError("The two passwords are not the same")
    return first


def run_account_command(args: argparse.Namespace, accounts: AccountService, web_address: Callable[[], str]) -> None:
    """Runs one `orylunex account` command; InvalidError, ConflictError or NotFoundError says why it was refused.
    `web_address`: where the web app is, unless its options say otherwise. An error of the settings ends `setup` only,
    before it changes anything."""
    if args.account_command == "setup":
        address = web_address()
        accounts.check_not_set_up()
        name = args.name
        if name is None:
            name = accounts.first_admin().name
            if not args.password_stdin:
                name = input(f"Name [{name}]: ").strip() or name
        person = accounts.setup(name, read_password(args.password_stdin))
        print(f"Sign in as {person.name} at {address}, or at the address you chose for orylunex serve")
    elif args.account_command == "password":
        person = accounts.person_named(args.name)
        accounts.set_password(person.name, read_password(args.password_stdin))
        print(f"New password for {person.name}: their sessions have ended.")
    elif args.account_command == "admin":
        print(f"{accounts.make_admin(args.name).name} is an active admin.")
