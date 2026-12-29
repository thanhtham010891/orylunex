"""The thread that looks for the backup of today. Apart from the scheduler, whose jobs run one after another, and whose
first pass the server waits for."""

import threading

from orylunex.backups.service import BackupService

EVERY = 60
AFTER_FAILURE = 3600
STOP_WITHIN = 5
"""Seconds: launchd gives a service 20 to end. A copy that takes longer dies with the process, and its unfinished file
is removed before the next one."""


class DailyBackup:
    def __init__(self, backups: BackupService):
        self._backups = backups
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="daily backup", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(STOP_WITHIN)

    def _run(self) -> None:
        while not self._stop.is_set():
            went_well = self._backups.look(self._stop.is_set)
            self._stop.wait(EVERY if went_well else AFTER_FAILURE)
