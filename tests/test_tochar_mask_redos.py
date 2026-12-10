"""CodeQL py/redos on pgfixes._TOCHAR_MASK_RE: the quoted-string part of the
argument scan was ambiguous (a '' pair is one escaped quote, or a close plus an
open), so a failing match backtracked exponentially."""
from __future__ import annotations

import time

import pytest

from core import pgfixes


@pytest.mark.parametrize("n", [14, 300])
def test_tochar_mask_regex_does_not_backtrack_exponentially(n):
    sql = "TO_CHAR('" + "'' ''" * n + "x"        # no closing paren: the match must fail fast
    start = time.perf_counter()
    assert pgfixes._TOCHAR_MASK_RE.search(sql) is None
    assert time.perf_counter() - start < 1.0


def test_tochar_mask_regex_still_captures_the_mask():
    sql = "TO_CHAR(d, 'YYYY-MM-DD')"
    assert pgfixes._TOCHAR_MASK_RE.search(sql).group(1) == "YYYY-MM-DD"
    sql = "TO_CHAR(COALESCE(a, 'it''s'), 'DD''Mon')"
    assert pgfixes._TOCHAR_MASK_RE.search(sql).group(1) == "DD''Mon"
