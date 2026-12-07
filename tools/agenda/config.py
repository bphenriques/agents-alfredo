"""What Nix fills in, and the zone the calendars are read in."""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("@calendarsRoot@")
DEFAULT = "@defaultCalendar@"  # the folder new events and tasks go to
SYNC = "@syncCalendars@"  # pushes the vdir to its servers, so a change shows elsewhere at once
ZONE = ZoneInfo(os.environ.get("TZ") or os.path.realpath("/etc/localtime").split("zoneinfo/")[-1])
