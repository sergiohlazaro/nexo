from datetime import datetime
from zoneinfo import ZoneInfo

from nexo.web.formatting import local_datetime


def test_stored_utc_is_shown_in_local_time():
    madrid = ZoneInfo("Europe/Madrid")
    winter = datetime(2026, 11, 27, 10, 2)  # naive = UTC, as stored in the database
    summer = datetime(2026, 7, 1, 10, 2)
    assert local_datetime(winter, tz=madrid) == "27/11/2026 11:02"
    assert local_datetime(summer, tz=madrid) == "01/07/2026 12:02"
    assert local_datetime(winter, "%d/%m/%Y", tz=madrid) == "27/11/2026"


def test_none_is_rendered_as_dash():
    assert local_datetime(None) == "—"
