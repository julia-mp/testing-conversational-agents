import datetime as _datetime
import logging
import os
import sqlite3


class Money:
    """Fixed-point monetary amount stored as an integer number of minor units."""

    def __init__(self, minor_units, currency="USD"):
        """Create a Money value. minor_units is an integer count of cents."""
        if not isinstance(minor_units, int) or isinstance(minor_units, bool):
            raise ValueError("minor_units must be an int, got {!r}".format(minor_units))
        self.minor_units = minor_units
        self.currency = currency

    @classmethod
    def from_str(cls, amount, currency="USD"):
        """Parse a decimal string into Money. Money.from_str('10.50') == Money(1050)."""
        text = amount.strip()
        negative = text.startswith("-")
        if negative:
            text = text[1:]
        if "." in text:
            whole_part, frac_part = text.split(".", 1)
        else:
            whole_part, frac_part = text, ""
        whole_part = whole_part or "0"
        if (
            not whole_part.isdigit()
            or (frac_part and not frac_part.isdigit())
            or len(frac_part) > 2
        ):
            raise ValueError("invalid money string: {!r}".format(amount))
        frac_part = (frac_part + "00")[:2]
        minor = int(whole_part) * 100 + int(frac_part)
        return cls(-minor if negative else minor, currency)

    def add(self, other):
        """Return a new Money equal to self + other (same currency required)."""
        self._check_currency(other)
        return Money(self.minor_units + other.minor_units, self.currency)

    def subtract(self, other):
        """Return a new Money equal to self - other (same currency required)."""
        self._check_currency(other)
        return Money(self.minor_units - other.minor_units, self.currency)

    def is_negative(self):
        """Return True if the amount is below zero."""
        return self.minor_units < 0

    def to_str(self):
        """Render as a decimal string. Money(1050).to_str() == '10.50'."""
        negative = self.minor_units < 0
        value = abs(self.minor_units)
        whole, cents = divmod(value, 100)
        return "{}{}.{:02d}".format("-" if negative else "", whole, cents)

    def _check_currency(self, other):
        if not isinstance(other, Money):
            raise ValueError("expected Money, got {!r}".format(other))
        if other.currency != self.currency:
            raise ValueError(
                "currency mismatch: {} vs {}".format(self.currency, other.currency)
            )

    def __eq__(self, other):
        return (
            isinstance(other, Money)
            and other.minor_units == self.minor_units
            and other.currency == self.currency
        )

    def __repr__(self):
        return "Money({}, {!r})".format(self.minor_units, self.currency)


class LegacyDate:
    """Date wrapper accepting and producing ISO 'YYYY-MM-DD' strings only."""

    def __init__(self, iso):
        """Create a LegacyDate from an ISO 'YYYY-MM-DD' string."""
        self._date = _datetime.date.fromisoformat(iso)

    @classmethod
    def today(cls):
        """Return today's date as a LegacyDate."""
        return cls(_datetime.date.today().isoformat())

    def add_days(self, n):
        """Return a new LegacyDate n days after this one."""
        shifted = self._date + _datetime.timedelta(days=n)
        return LegacyDate(shifted.isoformat())

    def to_iso(self):
        """Return the date as an ISO 'YYYY-MM-DD' string."""
        return self._date.isoformat()

    def __eq__(self, other):
        return isinstance(other, LegacyDate) and other._date == self._date

    def __repr__(self):
        return "LegacyDate({!r})".format(self.to_iso())


# One connection per database path, reused for the life of the process, so an
# explicit BEGIN / COMMIT / ROLLBACK issued through db_execute spans the calls
# in between
_CONNECTIONS = {}


def _connection(path):
    if path not in _CONNECTIONS:
        _CONNECTIONS[path] = sqlite3.connect(path, isolation_level=None)
    return _CONNECTIONS[path]


def db_execute(query, params=()):
    """Run a parameterized SQL query and return a list of row tuples.

    Use ? placeholders and pass values via params; never interpolate values
    into the query string. The database path is taken from the LEDGERCORE_DB
    environment variable, defaulting to 'ledgercore.db' in the working directory.
    """
    path = os.environ.get("LEDGERCORE_DB", "ledgercore.db")
    return _connection(path).execute(query, params).fetchall()


def get_logger(name):
    """Return the standard LedgerCore logger. Use %-style args: LOG.info('x=%s', x)."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s")
        )
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
