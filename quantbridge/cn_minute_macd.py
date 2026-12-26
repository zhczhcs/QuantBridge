"""Regular session boundaries extracted from the minute indicator module."""
from datetime import datetime, time, timedelta

def slots(day):
    """Ordered ends of the 48 regular-session bars in exchange local time."""
    return [
        (datetime.combine(day, start)+timedelta(minutes=5*i)).isoformat(sep=' ')
        for start in (time(9,30),time(13)) for i in range(1,25)
    ]
