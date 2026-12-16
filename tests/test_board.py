"""sync/board.py: who may open the media library besides staff (monday People, "SFR Vorstand")."""
import pytest

from sync import board

DOMAIN = "board.test"


def _item(i, email, ticked=True):
    return {"id": str(i), "column_values": [{"id": board.COL_EMAIL, "text": email},
                                            {"id": board.COL_BOARD, "text": "v" if ticked else ""}]}


def test_parse_keeps_ticked_valid_addresses_lowercased():
    first = "P1@" + DOMAIN.upper()
    got, bad = board.parse([_item(1, first), _item(2, "p2@" + DOMAIN, ticked=False), _item(3, ""),
                            _item(4, "not an address"), _item(5, first.lower())])
    assert got == {first.lower(): 1}
    assert bad == ["3", "4"]


def test_check_refuses_empty_and_large_drop():
    assert board.check(0, 9)
    assert board.check(4, 9)          # more than half gone
    assert board.check(5, 9) is None
    assert board.check(9, 0) is None


class FakeMon:
    def __init__(self, items):
        self.items = items

    def gql(self, query, variables=None):
        return {"boards": [{"items_page": {"cursor": None, "items": self.items}}]}
