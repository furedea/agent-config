from dataclasses import dataclass


class Team:
    __slots__ = ("_members",)

    def __init__(self):
        self._members = []

    def join(self, member):
        if member in self._members:
            raise ValueError(f"cannot join {member.name}: already a member")
        if len(self._members) >= 12:
            raise ValueError("cannot join: the team is at capacity")
        self._members.append(member)


class Order:
    __slots__ = ("_lines",)

    def __init__(self):
        self._lines = []

    def add_line(self, line):
        if line.quantity <= 0:
            raise ValueError(f"cannot add {line.sku}: quantity must be positive")
        self._lines.append(line)


class CashDrawer:
    __slots__ = ("_notes",)

    def __init__(self):
        self._notes = {}

    def dispense(self, denomination, count):
        if self._notes.get(denomination, 0) < count:
            raise ValueError(f"cannot dispense {count} x {denomination}: not enough in the drawer")
        self._notes[denomination] -= count


class MemberList:
    __slots__ = ("_members",)

    def __init__(self):
        self._members = []

    def add(self, member):
        if member in self._members:
            raise ValueError(f"cannot add {member.name}: already a member")
        self._members.append(member)


@dataclass(slots=True)
class CsvRow:
    cells: list[str]


class EventLog:
    __slots__ = ("_entries",)

    def __init__(self):
        self._entries = []

    def record(self, entry):
        self._entries.append(entry)


@dataclass(slots=True)
class Invoice:
    lines: list[str]

    @property
    def line_count(self):
        return len(self.lines)
