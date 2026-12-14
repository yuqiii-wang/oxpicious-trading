"""The Aliyun WAF JS challenge (``acw_sc__v2``) on static.sse.com.cn's
listed-company disclosure paths.

A GET of a ``/disclosure/listedinfo/`` PDF answers HTTP 200 with a small
HTML page whose script carries ``arg1`` (40 hex chars) and computes the
``acw_sc__v2`` cookie the browser must present on its reload: arg1's
characters are permuted through a fixed 40-position list, then XORed
(two hex digits at a time) against the fixed mask below. The cookie
lives one hour and is scoped to the registrable domain (.sse.com.cn),
so one solve amortizes over every PDF in the sweep.

Decoded from the served challenge page and probe-verified 2026-12-13
(600000 FY2025 annual report, 36 MB PDF, downloaded through the solve).
The fund disclosure paths (temps/sse_fund_reports corpus) are NOT
challenged; the query.sse.com.cn list APIs are not either.
"""
from __future__ import annotations

import re
from typing import Tuple

import requests


class AcwScV2Challenge:
    """Solver for the Aliyun ``acw_sc__v2`` JS challenge."""

    COOKIE_NAME = "acw_sc__v2"
    COOKIE_DOMAIN = ".sse.com.cn"

    # The fixed permutation the challenge JS applies to arg1 (1-based
    # positions: outPutList[j] = arg1[posList[j] - 1]).
    POS_LIST: Tuple[int, ...] = (
        0xF, 0x23, 0x1D, 0x18, 0x21, 0x10, 0x01, 0x26, 0x0A, 0x09,
        0x13, 0x1F, 0x28, 0x1B, 0x16, 0x17, 0x19, 0x0D, 0x06, 0x0B,
        0x27, 0x12, 0x14, 0x08, 0x0E, 0x15, 0x20, 0x1A, 0x02, 0x1E,
        0x07, 0x04, 0x11, 0x05, 0x03, 0x1C, 0x22, 0x25, 0x0C, 0x24,
    )
    MASK = "3000176000856006061501533003690027800375"

    _RE_ARG1 = re.compile(r"arg1\s*=\s*'([A-Fa-f0-9]+)'")

    @classmethod
    def is_challenge(cls, resp: requests.Response) -> bool:
        """True when the response is the challenge page, not the payload.

        The marker ``arg1='...'`` is unique to the challenge script; the
        sniff reads only the response's head, so a multi-MB PDF costs
        nothing to rule out (its first bytes are the %PDF header).
        """
        return resp.content[:8000].find(b"arg1='") >= 0

    @classmethod
    def solve(cls, arg1: str) -> str:
        """arg1 → the cookie value (permute, then XOR against the mask).

        Mirrors the challenge JS exactly: unmatched output slots stay
        empty (the JS joins the same way, so a shorter arg1 yields a
        shorter cookie — the observed arg1 is 40 chars).
        """
        out: list[str] = [""] * len(cls.POS_LIST)
        for i, ch in enumerate(arg1):
            for j, pos in enumerate(cls.POS_LIST):
                if pos == i + 1:
                    out[j] = ch
        arg2 = "".join(out)
        parts: list[str] = []
        for i in range(0, min(len(arg2), len(cls.MASK)), 2):
            value = int(arg2[i:i + 2], 16) ^ int(cls.MASK[i:i + 2], 16)
            parts.append("%02x" % value)
        return "".join(parts)

    @classmethod
    def arm(cls, session: requests.Session,
            resp: requests.Response) -> bool:
        """Solve the challenge carried by *resp* and set the cookie on
        *session*. True when armed (a retry can go out immediately)."""
        m = cls._RE_ARG1.search(resp.text)
        if not m:
            return False
        session.cookies.set(
            cls.COOKIE_NAME, cls.solve(m.group(1)), domain=cls.COOKIE_DOMAIN,
        )
        return True
