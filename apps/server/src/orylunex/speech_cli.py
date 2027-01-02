"""`orylunex speech install`: fetches what turns speech into text, for the setting `speech`."""

import argparse
import sys

from orylunex import config
from orylunex.service_parts import named, whole
from orylunex.speech.download import DownloadError, install
from orylunex.speech.models import LANGUAGES, SpeechFolder


def add_speech_command(sub: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    speech = sub.add_parser("speech", help="Turn recordings into text: install the languages people speak")
    actions = speech.add_subparsers(dest="speech_command", required=True)
    about = (
        "Download what turns speech of a language into text, about 40 MB each, to the folder speech/ next to the"
        " database. Recordings are turned into text in the browser of each person: none is sent anywhere"
    )
    command = actions.add_parser("install", help=about, description=about)
    names = ", ".join(f"{language.code} ({language.name})" for language in LANGUAGES.values())
    command.add_argument("languages", nargs="+", choices=sorted(LANGUAGES), metavar="LANGUAGE", help=names)


def run_speech_command(args: argparse.Namespace) -> int:
    if not args.db.absolute().parent.is_dir():
        print(f"Error: there is no folder {args.db.absolute().parent}. Start Orylunex once first.", file=sys.stderr)
        return 1
    folder = SpeechFolder(args.db)
    for code in dict.fromkeys(args.languages):
        language = LANGUAGES[code]
        try:
            install(folder, language, lambda text: print(text, flush=True))
        except DownloadError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\nStopped. Nothing was kept of the file under way.", file=sys.stderr)
            return 1
        print(f"{language.name} is installed in {folder.path}")
    if not config.speech():
        print("Speech is off. To turn it on, write speech = true in config.toml next to the database, then restart.")
    return 0


def speech_note(args: argparse.Namespace) -> str | None:
    """What `orylunex config` adds when speech is on, and cannot work yet."""
    if config.speech() and not SpeechFolder(args.db).languages():
        codes = " ".join(sorted(LANGUAGES))
        command = f"orylunex{named(whole(args.db))} speech install {codes}"
        return f"speech is on, but no language is installed. For all of them, or name those you need: {command}"
    return None
