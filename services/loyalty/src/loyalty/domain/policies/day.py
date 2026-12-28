from datetime import UTC, datetime
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")


def start_of_lima_day(moment: datetime) -> datetime:
    local = moment.astimezone(LIMA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
