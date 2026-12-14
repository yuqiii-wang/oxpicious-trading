"""Keyword-pass holder-table extraction for builds.financial_report.

The report Markdown (pymupdf4llm, written beside the PDF by the owning
downloader) carries

  · stock reports (FY / H1 / Q1 / Q3) — the two top-10 tables
    ``前10名股东持股情况`` (label_dim holder_list_type shareholder_full)
    and ``前10名无限售条件股东持股情况`` (shareholder_float);
  · fund reports (FY) — ``期末上市基金前十名持有人`` / ``前10名基金
    份额持有人`` (fund_holder).

MARKER matching (fund tables) reads the MD with ``**`` and ``<br>``
stripped (pymupdf4llm breaks phrases like 前**10** 名股东). TABLE ROWS keep
each ``<br>`` as a SPACE: a line-broken NUMBER then heals (``698,132,45
5.00`` → 698,132,455.00), two counts sharing a cell never glue
(``1,005,840,400 2,038,000`` is an A+H holder's two share classes, where
the <br>-stripping read one 10^16 count) and a Latin name keeps its word
boundary (``HKSCC NOMINEES LIMITED``).

TABLE-FIRST LOCATION (stock reports, 2026-12-05). The converter renders
the headings unpredictably — a text line, a table row, fused into the
table's own header cells (``…的股东或前 | 持股比例 | 10 名股东持股情况``),
    or chopped across cells — so a heading regex is no reliable anchor (it
    filed the whole full list under the float heading and lost the other
    list). Every holder table DOES have a header row naming the name column
    (股东名称): each such row starts a table, the table's own header + heading
    vocabulary names its list (:func:`_table_kind` — the full list carries the
    持股比例 / 股东性质 columns, the float list says 无限售 / 股份种类; a 优先股
    / 转融通 table is none of ours), and the most complete table of a list is
    the list. A table continues across a page break (blank lines, the folio,
    the running footer, the 续表 label, the page's slogan banner) and over
    its own repeated header.

TABLE-ROW GRAMMAR — one printed holder row is split several ways by the
converter, so the rows of a table are regrouped (:class:`_HolderGrouper`)
before they are parsed:

  · the LEADING / TRAILING empty cells of a row are kept (a multi-level
    header's ``|||持股数量|（%）|`` sits in columns 3+; dropping them moved
    the labels over the name column and onto the first holder's name);
  · a number cut across CELLS is rejoined (``3`` + ``,242,810,791``;
    ``185,`` + ``360,838``; ``6,596,3`` + ``06,947``; the count's head may
    sit after the ratio in the ratio cell — ``0.31% 12`` + ``,452,638``), and
    so is a ratio cut at its decimal point (``…自然人 0.5`` + ``6% …``);
  · a name wrapped across ROWS is reassembled cell by cell: a row carrying
    the rank (a 序号 cell or a printed ``N、`` prefix) opens a holder; a
    VALUE row (a % cell or a count ≥ 100) carries its numbers; a numberless
    row is the head or the tail of the holder beside it — the join that
    reads as a complete name decides. The punctuation the converter dropped
    to the row below a wrapped name (`,,` ``.``) is layout scrap, and so is
    the rest of that row: the numbers stay the head row's;
  · an A+H holder's second share-class row (``、|2,038,000|H股`` — numbers,
    a class label, no name) belongs to the holder above and its count ADDS;
  · a cell holding name + nature + ratio + count fused together
    (``…－广东恒会股权 其他 0.93% 43,032,108``) is split back into columns;
  · the ratio is the row's % cell, else the first bare decimal in (0, 100)
    after the name (stock tables print ``26.34`` with no sign; the fund
    tables print it in their last column). A % cell above 100 lost its
    decimal point in the layout and is repaired only when unambiguous
    (``2244%`` → 22.44, ``206%`` → 2.06) — a leading zero marks the same
    loss below one (``096%`` → 0.96); otherwise the ratio is unknown —
    never 0, never a trailing count;
  · note rows (说明 / 关联关系 / 融资融券 / 合计 …) end the table, but a
    STATUS cell reading 不适用 inside a holder row does not (it used to
    abandon the list mid-way); the next table's heading — rendered as a
    row, often fused with the previous holder's wrapped tail — ends it too
    and the tail is kept;
  · the holders an issuer prints BEYOND the ten (a tie group at the tenth
    place — seven holders of one count at 000063; 牧原 prints eleven) are
    the list's own rows when each reads as the list's next line
    (:func:`_overflow_row`); a note row the scan read past the table's end
    never is;
  · every count is WITNESSED. Each row's ratio implies the share capital
    the table's other rows agree on, so a count that implies another
    capital yields to the one number among the row's own cells that
    implies it (:func:`_repick_row_counts`); the stock report's two lists
    are then reconciled holder by holder (:func:`_heal_cut_counts`) — the
    other list's count for the same holder heals a cut one, a ratio that
    lost its point is repaired, and a count nothing vouches for is stored
    as unknown, never as a number known to be wrong.

The table pass reads EVERY report. The LLM fallback for a report that
yielded no holder row is gated in ``builds.financial_report.__main__``
on the report kind (a stock quarterly and a fund H1 carry their holder
table; a fund quarterly does not).
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from builds.financial_report.models import (
    HolderRow, StockReportDividendRow, TAG_PERIOD_END)
from builds.financial_report.holder_registry import normalize_holder_name
from _common.labels import STOCK_REPORT_DIVIDEND_KIND_CODE

logger = logging.getLogger(__name__)

# MD inline noise stripped before matching/parsing.
_MD_NOISE = ("**", "<br>", "<u>", "</u>", "<sup>", "</sup>")
# the same noise on TABLE ROWS, where a <br> stays as a space
_MD_ROW_NOISE = ("**", "<u>", "</u>", "<sup>", "</sup>")

# fund holder-section marker regex → list_type (label_dim
# 'holder_list_type'): 期末上市基金前十名持有人 / 前10名基金份额持有人.
# Matching runs against the NO-PIPE text of each line (table pipes split
# the phrases). The stock tables are located table-first (_scan_stock_tables).
_HEADING_FUND = re.compile(
    r"(?:期末上市基金)?前\s*(?:10|十)\s*名(?:基金份额)?持有人")

# the list a holder-shaped table belongs to (label_dim holder_list_type
# for 0 / 1 / 2; -1 = a holder-shaped table that is none of ours)
_KIND_FULL, _KIND_FLOAT, _KIND_FUND, _KIND_OTHER = 0, 1, 2, -1

# Row-text markers that END a holder table (notes / totals after the ten
# printed rows) or name a table that is no holder list. 一致行动 / 表决权
# are not among them: a holder row's own status cell may read ``一致行动人
# 质押``, and every note row that mentions them also says 说明 / 关联关系.
_ROW_EXCLUDE = re.compile(
    r"战略投资者|上述股东|关联关系|融资融券|回购专户|转融通|出借|"
    r"合计|说明|不适用|注[:：]")
_RE_PREF = re.compile(r"前\s*(?:10|十)\s*名优先股")
# the 限售股份变动情况 table — holder-shaped, and its rows carry a % (the
# 25% a director may sell each year) — names its columns 期初限售股数 /
# 限售原因 / 解除限售日期
_RE_LOCKUP = re.compile(r"限售原因|解除限售|期初限售|限售股数")
# the HK 《证券及期货条例》 substantial-shareholder table: holder-shaped
# and it carries ratios, but its columns are 身份（权益类别） / 权益性质
# and its rows 好仓 / 淡仓 capacities — no top-10 list
_RE_SFO_HEAD = re.compile(r"身份[（(]|权益类[别型]|权益性质|好仓|淡仓")
_RE_SFO_TITLE = re.compile(r"证券及期货条例|证券与期货条例")
# the heading that announces a stock holder table — a text line, a table
# row or picture text: the table that follows is a holder list even when
# the converter dropped its header row
_RE_HEADING_STOCK = re.compile(r"前\s*(?:10|十)\s*名")
# a holder table's header row names the NAME column
_RE_NAME_HEADER = re.compile(r"(?:股东|持有人)名\s*称")
# … spelled INTERLEAVED. The converter sets the lines of a two-line cell
# beside the next column's, so the label arrives in pieces around the float
# list's own heading and a stacked nature word: ``股东名|前10 称|`` (``称``
# under ``前10``), ``…股|前10名无限 名称|售条件…``, ``…券投资基金<br>股|前10名无限<br>
# 名称|…``, ``…股东|其他<br>名称|0.95%``, ``股名称`` (its first 股 dropped to
# the row above), ``东名称`` (dropped altogether). Between the pieces only
# the float list's heading vocabulary, a nature word's characters, digits
# and spaces may stand, within 16 characters — a holder's name, a note
# row or a prose line never reads that way (2026-12-06 corpus study: the
# quarterly reports' fused boundary rows and the annual reports' note
# blocks above the float table).
_RE_NAME_LABEL_PIECES = re.compile(
    r"股[东名]{0,2}"
    r"[前\d十名无限售条件股东持股情况境内外自然人其他基金理财产品等]{0,16}"
    r"(?:名称|称)"
    r"|东名称")
# the float list's mark with the same interleaving tolerated (``前10名无限``
# | ``持有无`` … ``售条件``): 无 followed by its own vocabulary and 售
_RE_FLOAT_MARK = re.compile(r"无限售|流通股股东|无[限售条件股份东持股名情况]{0,8}售")
# the cut forms of the ratio / nature column labels (``持股比`` over ``例``,
# ``股东性`` over ``质``) — the FULL list's columns, however the row is cut
_RE_FULL_MARK = re.compile(r"比例|性质|持股比|股东性")
# the aggregate footer's label cell (前10名 / 前十名 …)
_RE_AGG_LABEL = re.compile(r"^前\s*(?:10|十)\s*名")
# how far below a heading the table it announces may start
_HEADING_REACH = 12
# a non-table line longer than this is PROSE (a paragraph), not a heading /
# caption: the kind of a table never reads it as context
_PROSE_LINE_CHARS = 60

# A holder data row's name cell holds a CJK ideograph or a Latin letter;
# cells of digits / punctuation / column labels alone are not names.
_RE_NAME_TEXT = re.compile(r"[\u4e00-\u9fffA-Za-z]")

# Column labels: a holder NAME cell is never the table's own header label.
# The last line holds the pieces a narrow column chops a label into
# (``东名称`` of 股东名称, ``持有有限售条件``, ``结情况`` of 冻结情况).
_HEADER_LABEL_TOKENS = (
    "报告期末|优先股|普通股|无限售|有限售|持有|被持有|持有人|股东|股份|份额|持股|"
    "名称|性质|比例|数量|状态|种类|情况|期内|期末|增减|变动|质押|冻结|标记|恢复|"
    r"如有|总数|序号|排名|单位|项目|或|的|及|数|量|户|股|份|（|）|\(|\)|\s|"
    r"东名称|条件|结情况|持股比|股东性|股份种|称|质|例")
_RE_HEADER_LABEL = re.compile(r"^(?:" + _HEADER_LABEL_TOKENS + r")+$")
# a rank cell the conversion fused with the next SECTION's number and title
# (``11 .3期末基金`` / ``11 8.3 期末基金`` on an ETF report's feeder-fund
# row): the rank alone — a space must follow the rank, so a product line
# that opens with a decimal number (``2.5号…``) never reads as one
_RE_RANK_SECTION = re.compile(
    r"([1-9]\d?)\s+(?:\d{1,2}\s*)?[.．]\s*\d{1,2}\s*(?=[\u4e00-\u9fff])")
# the next section's heading an ETF report's feeder-fund row carries fused
# into its cells (``…联接基金`` + ``管理人的从业人员持有`` | ``188,929,700.00`` +
# ``本基金的情况``): the heading is cut, the count kept; the cut sits before
# ``管理人`` whichever of the two the ``基金`` belongs to
_RE_FUND_NOTE = re.compile(r"管理人的从业人员持有(?:本(?:开放式)?基金(?:的情况)?)?\s*$")
_RE_FUND_NOTE_REST = re.compile(r"^(.*?)\s*(?:本(?:开放式)?基金的情况|的情况)\s*$")
# the practitioner table's own header under an ETF report's holder list
# (``项目 持`` | ``有份额总数（份）`` | ``占基金总份额比例``), and its one
# data row (``基金管理人所`` | ``有从业人员持`` | ``有本基金``): the list is
# over — the practitioners' aggregate is no holder of the top-ten list
_RE_FUND_SUBHEAD = re.compile(r"项目.*份额总数|持有份额总数|占基金总份额比例")
_RE_FUND_PRACTITIONER = re.compile(
    r"^(?:基金|本基金)?管理人的从业人员持有本(?:开放式)?基金")


def _cut_fund_note(cell: str) -> str:
    """A cell freed of the fund report's practitioner-section heading the
    conversion fused into it — the heading's tail off a name cell / a count
    cell, a cell that is the heading alone emptied; the cell unchanged when
    it holds neither."""
    text = cell.strip()
    if not text:
        return cell
    m = _RE_FUND_NOTE.search(text)
    if m:
        # what precedes the heading is the name / count; a mere scrap (the
        # heading's own first characters) leaves nothing
        head = text[: m.start()].strip()
        return (head.rstrip(" ,，、;；")
                if len(head) >= 2 and head not in ("基金", "金") else "")
    m = _RE_FUND_NOTE_REST.match(text)
    return m.group(1).strip() if m else cell


def _cut_rank_section(cells: List[str]) -> List[str]:
    """A row's cells with a 序号 cell that carries the next section's number
    and title (``11 .3期末基金`` / ``11 8.3 期末基金`` on an ETF report's
    feeder-fund row) reduced to the rank alone — a plain rank column for
    every rule that follows; the cells as they are for every other row."""
    first = next((i for i, c in enumerate(cells) if c), None)
    m = _RE_RANK_SECTION.match(cells[first]) if first is not None else None
    if not m:
        return cells
    out = list(cells)
    out[first] = m.group(1)
    return out

# Section-heading / column-header vocabulary: a row carrying enough of it
# is the NEXT table's heading rendered as a row (often fused with the
# previous holder's wrapped name tail). Holder names never contain these.
_HEADING_WORDS = ("股东名称", "持有人名称", "持股情况", "无限售", "股份种类",
                  "股份数量", "股东总数")
# where the heading starts inside a cell of a fused boundary row
_RE_HEADING_START = re.compile(
    r"前\s*(?:10|十)\s*名|股东名称|持有人名称|持股情况|无限售|股份种类|股份数量")

# number cells: digits with , separators, optional decimal, optional 万股/万份 suffix
_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(万[股份])?")
_PCT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*%")

# A pure number cell: one or more counts separated by whitespace, each
# optionally parenthesized (an accounting negative) — a two-count cell is
# an A+H holder's two share classes. Footnote markers are stripped first.
_RE_NUMBER_CELL = re.compile(
    r"\(?\d[\d,]*(?:\.\d+)?\)?(?:\s+\(?\d[\d,]*(?:\.\d+)?\)?)*")
# a number whose every comma group is well-formed (3 digits after the first)
_RE_WELL_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})*")
_RE_CUT_LEAD = re.compile(r"\d{1,3}(?:,\d{3})*(?:,\d{1,2})?")
_RE_INCOMPLETE_TAIL = re.compile(r",\d{0,2}$")
# the remainder of a number cut inside a comma group: a leading zero or a
# complete tail group marks it (a bare short remainder is indistinguishable
# from the next column's own count and is left alone)
_RE_CUT_REST = re.compile(r"0\d+|\d{1,2}(?:,\d{3})+")
# a count's footnote marker — ``注2`` or bracketed ``（注2）``
_RE_FOOTNOTE = re.compile(r"\s*[（(]?注\d{1,2}[）)]?")
# the punctuation the converter drops to the row below a wrapped name
_RE_SCRAP = re.compile(r"[,，.．、;；]+")
# a number cell's trailing unit / share-class label (``万股``, ``A股``)
_RE_CELL_TAIL = re.compile(r"(万[股份])?(?:\s*[ABH]?股)?\s*$")
# a rank: a leading 序号 cell, or a printed N、 prefix on the name cell
_RE_RANK_CELL = re.compile(r"[1-9]\d?")
_RE_RANK_PREFIX = re.compile(r"(\d{1,2})\s*[、.．]")
_RE_RANK_FUSED = re.compile(r"([1-9]|1[0-2])(?=[\u4e00-\u9fff])")

# a name + nature + ratio + count fused into ONE cell (the head is lazy:
# the nature words go to the nature group, not to the name)
_RE_FUSED_CELL = re.compile(
    r"^(?P<head>.*?[\u4e00-\u9fffA-Za-z)）”\"])\s*"
    r"(?:(?P<nature>境内国有法人|国有法人|境内非国有法人|非国有法人|境外非国有法人|境内一般法人|"
    r"一般法人|境外法人|境内法人|境内自然人|境外自然人|自然人|外资股东|国家股|国有股|"
    r"基金、理财产品等?|理财产品等?|其他)\s*)?"
    r"(?P<ratio>\d{1,4}(?:\.\d+)?\s*%)\s*(?P<count>\d[\d,]*(?:\.\d+)?)?\s*$")
# a cell that is only a holder NATURE word — never a holder's name
_RE_NATURE_CELL = re.compile(r"(?:法人|自然人|股东)$|^(?:其他|基金、理财产品等?)$")
_RE_NATURE_HEAD = re.compile(
    r"^(?:国有|境外|境内|非国有|一般|外资|基金、理财产品|理财产品|其他|国家股|"
    r"国有股|QFII|RQFII|社保基金|保险|银行|信托|券商|证券|私募|公募)")

# a cleaned name that ends mid-word (the PDF wrapped it onto the next row)
_RE_INCOMPLETE_NAME = re.compile(
    r"(?:[－:：]|有限|股份有|有限责|责任公|份有限|份公|有限公|股份|有|股|份)$")
# a cleaned name that reads complete on its own
_RE_COMPLETE_NAME = re.compile(
    r'(?:公司|银行|基金|中心|集团|大学|学院|医院|工厂|研究所|研究院|事务所|合作社|'
    r'商行|信托|局|厅|部|委|会|署|处|所|司|行|社|校|院|厂|店|站|队|组合|计划|产品|'
    r'账户|资金|年金|理财|企业|[)）)”"\d沪深]'
    r'|(?i:limited|ltd|inc|llc|plc|ag|bank|association|foundation|trust|'
    r'company|corp|fund|insurance|holdings|group|co|s\.a|n\.a|b\.v|gmbh))$')

# 股东性质 vocabulary (cells in the full-table nature column)
_NATURE_HINT = re.compile(
    r"境内国有法人|国有法人|境内非国有法人|非国有法人|境外非国有法人|境内自然人|境外自然人|"
    r"自然人|境外法人|境内法人|境内一般法人|一般法人|其他|基金、理财产品等?|理财产品等?|"
    r"资产管理|资管计划|信托|保险|银行|券商|证券公司|私募|公募|QFII|RQFII|"
    r"国家股|国有股|外资股|外资股东")

# a bare corporate suffix — a wrapped name's last line whose head was
# lost (``有限公司`` / ``伙企业(有限合伙)``): never a holder of its own
_RE_BARE_SUFFIX = re.compile(
    r"^(?:股份)?(?:有限)?(?:责任)?(?:公司|合伙企业(?:[(]有限合伙[)])?"
    r"|伙企业[(]有限合伙[)]|企业)$")
# a name that ended in a legal entity (a company / partnership / bank, a
# closed bracket): only an account or product tail may follow it
_RE_STRONG_END = re.compile(
    r"(?:公司|合伙企业(?:[(]有限合伙[)])?|银行|商行|集团|[)])$")
# a name piece led by a connector / separator / bracket — the tail of an
# account or product, which never opens a holder by itself
_RE_TAIL_LED = re.compile(r"^[－—–\-·(\[【及与和等]")
# a text led by a bare corporate suffix (``有限公司``) — the continuation
# of a name, never the start of one
_RE_SUFFIX_LED = re.compile(r"^(?:股份)?(?:有限)?(?:责任)?(?:公司|合伙企业)")
# a cell that is only the holder's alias parenthetical
_RE_ALIAS_ONLY = re.compile(r"^[(](?:以下)?简称[^()]*[)]$")

# a running footer / header a page break leaves between the rows of a table
_RE_RUNNING_FOOTER = re.compile(
    r"(?:年度报告|季度报告|半年度报告|中期报告|年报|季报|半年报|报告)"
    r"(?:全文|正文)?$")
# a page number / folio line (``52``, ``~ 59 ~``, ``42 / 174``, ``第 75页 共
# 83页``, ``第 58 页 共 65 页``, ``第71页，共79页``, ``第 1 页共 18 页``) — the
# ``共`` form needs the page word BETWEEN the two numbers (2026-12-06: the
# old pattern never matched it, and every table that broke across such a
# folio lost the rows after the break)
_RE_FOLIO = re.compile(
    r"[\s~～\-—–/，,]*第?\s*\d+\s*页?"
    r"(?:\s*[/共]\s*\d+\s*页?|\s*[，,、]?\s*共\s*\d+\s*页?)?"
    r"[\s~～\-—–/，,]*")
# a converter comment line — the hybrid lane's provenance markers (``<!--
# page 58/63: pymupdf4llm -->``, written at every page break since
# 2026-12-02) and the picture-text fences
_RE_MD_COMMENT = re.compile(r"^<!--.*-->$")
# a note row that merely MENTIONS 前10名 (it announces no table); the
# standard section heading (…表决权恢复的优先股股东数量及前十名股东持股
# 情况表) is no note row
_RE_NOTE_ROW = re.compile(r"说明|回购专户|融资融券|关联关系|战略投资者|之间|约定购回")
# a short personal name (2–4 CJK characters, · allowed)
_RE_PERSON = re.compile(r"[\u4e00-\u9fff·]{2,4}")
# text made of Latin letters / digits / punctuation only
_RE_LATIN_ONLY = re.compile(r"[A-Za-z0-9\s,.()\-–—&'/·]+")
# a name ending with a Chinese character
_RE_CJK_TAIL = re.compile(r"[\u4e00-\u9fff]$")
# a text opening with a Chinese character (the entity grammar's domain)
_RE_CJK_HEAD = re.compile(r"[\u4e00-\u9fff]")

# label_dim 'sec_type'
SEC_TYPE_ETF = 0
SEC_TYPE_STOCK = 2

# table bounds: lines one table may span (page-break furniture included),
# the blank / folio / footer / banner lines a page break may leave inside
# one table (nine blank lines, the folio, the running footer and three
# more blanks separate the halves of 云铝股份 2025FY's list), rows read
# from one table, the holder count that makes a list COMPLETE, and the
# magnitude that marks a holder's numbers (the smallest plausible share
# count — layout scraps read 0 / 00 / . / ,,).
_MAX_TABLE_SCAN = 200
_MAX_TABLE_GAP = 18
_MAX_TABLE_ROWS = 40
_COMPLETE_LIST_MIN = 5

# the magnitude that is a HOLDING (never a ratio column's percent): the
# counts two rows of one holder repeat / split between them
_COUNT_MIN = 1000.0
# a top-10 list's size: the rows a table holds beyond it are a note row the
# scan read past the table's end, or the tie group an issuer prints past
# the ten (_LIST_OVERFLOW_MAX of them, each admitted by _overflow_row)
_LIST_MAX_ROWS = 10
_LIST_OVERFLOW_MAX = 2
# the text an issuer prints AFTER a top-10 list — read as one more holder
# row when the scan ran past the table's end
_RE_OVERFLOW_NOTE = re.compile(
    r"说明|关联关系|一致行动|情况|合计|总计|小计|战略投资者|上述|以下|"
    r"注[:：]|前\s*10\s*名")
# a Latin holder's name (HKSCC NOMINEES LIMITED)
_RE_OVERFLOW_LATIN = re.compile(r"[A-Za-z]{2,}")
_VALUE_MIN = 100.0
# a numberless row after the last value row is a wrapped name tail only
# up to this length unless the name it would close is visibly incomplete
_TAIL_MAX = 12

_Holder = Tuple[str, Optional[str], Optional[float], Optional[float]]


def clean_md_line(line: str) -> str:
    for noise in _MD_NOISE:
        line = line.replace(noise, "")
    return line


def clean_md_line_no_pipes(line: str) -> str:
    """Marker-matching view of a line: noise + table pipes stripped."""
    return clean_md_line(line).replace("|", "")


def clean_md_table_line(line: str) -> str:
    """TABLE-ROW view of a line: noise stripped, each ``<br>`` KEPT as the
    line break it is — the row grammar folds it into a space when it reads
    a row's cells (:func:`_row_cells`), and the header rules read a fused
    row by its lines (:func:`_row_depth_texts`)."""
    for noise in _MD_ROW_NOISE:
        line = line.replace(noise, "")
    return line


def _parse_number(text: str) -> Optional[float]:
    m = _NUM.search(text)
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    if m.group(2):  # 万股 / 万份
        value *= 10_000
    return value


def _parse_ratio_pct(text: str) -> Optional[float]:
    m = _PCT.search(text)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def _split_row(line: str) -> list[str]:
    """One |...| table line → cell list."""
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _split_cells(line: str) -> List[str]:
    """One ``|a|b|c|`` table line → every cell, the LEADING and TRAILING
    empty ones included (the holder-row grammar is column-aligned)."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return text.split("|")


def _row_cells(line: str) -> List[str]:
    """One |...| table line → the holder-row grammar's cells (``<br>`` as a
    space, whitespace collapsed, column-aligned)."""
    return [re.sub(r"\s+", " ", c.replace("<br>", " ")).strip()
            for c in _split_cells(clean_md_table_line(line))]


def _joined(cells: List[str]) -> str:
    """A row's cells concatenated without separators (marker matching)."""
    return "".join(c.replace(" ", "") for c in cells)


def _join_cut_pair(left: str, right: str) -> Optional[str]:
    """ONE number out of two cells the converter split it into, or None
    when the two cells are not one cut number:
      ``3`` + ``,242,810,791``  |  ``185,`` + ``360,838``
      ``1,146`` + ``,811,600``  |  ``6,596,3`` + ``06,947`` (cut inside a
      comma group). The head may sit in the row's RATIO cell, after the
      ratio itself (``0.31% 12`` + ``,452,638`` → ``0.31% 12,452,638`` —
      left apart, the zero of an earlier column joined the count's scrap
      instead)."""
    if right.startswith(","):
        head = re.fullmatch(r"(.*?%)\s*(\d{1,3}(?:,\d{3})*,?)", left)
        if head:
            return f"{head.group(1)} {head.group(2)}{right}"
        if re.fullmatch(r"\d{1,3}(?:,\d{3})*,?", left):
            return left + right
        return None
    m = re.fullmatch(r"(\d{1,2}),(\d{3}(?:,\d{3})*)", right)
    if re.fullmatch(r"\d{1,2}", left) and m and len(left) + len(m.group(1)) == 3:
        return f"{left}{m.group(1)},{m.group(2)}"      # ``58`` + ``0,678,292``
    if (re.fullmatch(r"\d{1,3}(?:,\d{3})*,", left)
            and _RE_WELL_GROUPED.fullmatch(right)):
        return left + right
    if (re.fullmatch(r"\d{1,3}(?:,\d{3})*,\d{1,2}", left)
            and _RE_CUT_REST.fullmatch(right)):
        return f"{int(left.replace(',', '') + right.replace(',', '')):,}"
    return None


def _merge_split_numbers(cells: list[str]) -> list[str]:
    r"""Rejoin pymupdf4llm's split number cells (``3`` + ``,242,810,791``
    → ``3,242,810,791`` — the 2026-12-02 probes' float-table artifact, plus
    the comma-internal cuts met on 2026-12-05, see _join_cut_pair)."""
    out: list[str] = []
    i = 0
    while i < len(cells):
        cell = cells[i]
        while i + 1 < len(cells):
            merged = _join_cut_pair(cell, cells[i + 1])
            if merged is None:
                break
            cell = merged
            i += 1
        out.append(cell)
        i += 1
    return out


# a ratio the converter cut at its decimal point across two cells — its
# head left at the end of the holder's own cell after a letter, the rest
# opening the next (the narrow layout: ``…境内自然人 0.5`` | ``6% …``)
_RE_CUT_RATIO_HEAD = re.compile(r"^(.*[\u4e00-\u9fffA-Za-z）)】」]) (\d\.\d)$")
_RE_CUT_RATIO_REST = re.compile(r"^\d{1,2}\s*%")


def _join_cut_ratio(cells: list[str]) -> list[str]:
    """Rejoin a ratio cut at its decimal point across two cells: the head
    stays behind at the end of the holder's name cell, the rest opens the
    next (``…自然人 0.5`` | ``6% 15,573,800`` → ``…自然人`` |
    ``0.56% 15,573,800`` — read apart, the ratio was the rest alone and
    the head stayed on the name)."""
    out = list(cells)
    for i in range(len(out) - 1):
        head = _RE_CUT_RATIO_HEAD.match(out[i].strip())
        if head and _RE_CUT_RATIO_REST.match(out[i + 1].strip()):
            out[i] = head.group(1)
            out[i + 1] = head.group(2) + out[i + 1].strip()
    return out


def _heal_wrapped(text: str) -> str:
    """Rejoin a number the converter broke at a line wrap inside its cell
    — cut inside a comma group (``682,201,8 64`` → 682,201,864), right
    after a comma (``1,579,034, 041`` → 1,579,034,041), or right after a
    complete group (``1,549,132 ,621`` → 1,549,132,621 — the wrap opened
    the next group on the line below); the digits are regrouped from the
    right. A complete number before the space is a different count and
    stays apart (``1,077,531,700 2,038,000``)."""
    m = re.match(
        r"\(?(\d{1,3}(?:,\d{3})*(?:,\d{1,2}|,))\s+"
        r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?)(?=[^\d,]|$)", text)
    if not m:
        m = re.match(r"\(?(\d{1,3}(?:,\d{3})*)\s+(,\d{3})(?![\d,])", text)
        if not m:
            return text
        return f"{m.group(1)}{m.group(2)}" + text[m.end():]
    digits, _, decimals = m.group(2).partition(".")
    healed = f"{int(m.group(1).replace(',', '') + digits.replace(',', '')):,}"
    if decimals:
        healed += f".{decimals}"
    return healed + text[m.end():]


def _cell_core(text: str) -> Tuple[str, float]:
    """A number cell's count text and its scale: footnote markers stripped,
    a line-wrapped number healed, the trailing unit (``万股`` / ``万份`` →
    ×10,000) or share-class label (``3,242,810,791 A股``) cut. The decimals
    of a count the layout broke are restored (``48,267,771.0 0`` →
    ``48,267,771.00``); a decimal point left dangling at a grouped count's
    end is dropped (``365,971,142.`` — its digits fell to the row after a
    page break)."""
    core = _RE_FOOTNOTE.sub("", _heal_wrapped(text)).strip()
    core = _RE_SPLIT_DECIMAL.sub(r"\1.\2", core)
    core = _RE_SPLIT_DECIMAL_LATE.sub(r"\1\2", core)
    core = _RE_DANGLING_DECIMAL.sub(r"\1", core)
    scale = 1.0
    tail = _RE_CELL_TAIL.search(core)
    if tail:
        if tail.group(1):
            scale = 10_000.0
        core = core[: tail.start()].strip()
    return core, scale


# a grouped count's decimals the layout broke at a line wrap — right after
# its point, or with the point itself on the line below (``13,399,420 .00``)
_RE_SPLIT_DECIMAL = re.compile(r"(\d{1,3}(?:,\d{3})*)\.\s+(\d{1,2})(?![\d,])")
_RE_SPLIT_DECIMAL_LATE = re.compile(r"(\d{1,3}(?:,\d{3})*)\s+(\.\d{1,2})(?![\d,])")
# a grouped count's decimal point left dangling at the cell's end
_RE_DANGLING_DECIMAL = re.compile(r"(\d{1,3}(?:,\d{3})*)\.$")
# a ratio printed inside a number cell together with its count
_RE_CELL_RATIO = re.compile(r"\(?\d[\d,]*(?:\.\d+)?\)?\s*%")


def _cell_tokens(text: str) -> List[str]:
    """A pure number cell's count tokens, else [] — a number cell holds
    one count, or an A+H holder's two share classes."""
    core, _ = _cell_core(text)
    return core.split() if core and _RE_NUMBER_CELL.fullmatch(core) else []


def _cell_numbers(text: str) -> List[float]:
    """Every count of a pure number cell, else []. A token whose comma
    groups are malformed (``11,764,7050`` — a scrap fused onto a count) is
    a layout artifact and reads as no number rather than a 10× count; a
    leading zero marks a decimal that lost its point (``031`` → 0.31). A
    ratio fused with its count in one cell (``3.05% 162,239,714`` — the
    narrower layout a page break leaves) is not a count: it is taken out
    first, so the count is read and never the ratio."""
    core, scale = _cell_core(text)
    core = _RE_CELL_RATIO.sub("", core).strip()
    if not core or not _RE_NUMBER_CELL.fullmatch(core):
        return []
    values: List[float] = []
    for token in core.split():
        bare_token = token.strip("()")
        if "," in token and not _RE_WELL_GROUPED.fullmatch(bare_token.split(".")[0]):
            continue
        digits = bare_token.replace(",", "")
        if re.fullmatch(r"0\d+", digits):
            values.append(float(f"0.{digits[1:]}") * scale)
        else:
            values.append(float(digits) * scale)
    return values


def _is_decimal_cell(text: str) -> bool:
    """A number cell that prints a decimal — a ratio with no % sign: a
    decimal point, or a leading zero whose point the layout dropped."""
    return any("." in token or re.fullmatch(r"0\d+", token.strip("()"))
               for token in _cell_tokens(text))


def _holder_number(text: str) -> Optional[float]:
    """A pure number cell's first count, else None."""
    values = _cell_numbers(text)
    return values[0] if values else None


def _is_number_cell(text: str) -> bool:
    return bool(_cell_numbers(text)) or _pct_cell(text) is not None


def _pct_cell(text: str) -> Optional[Tuple[float, str]]:
    """(value, digits) of a cell's ``NN.NN%``, else None. A leading zero
    marks a decimal that lost its point, as in a count cell: ``096%`` /
    ``028%`` are 0.96 / 0.28 (the layout dropped the point after the zero;
    read as 96 they made a right count look 100× off its ratio)."""
    m = re.search(r"\(?\d[\d,]*(?:\.\d+)?\)?\s*%", _heal_wrapped(text))
    if not m:
        return None
    core = (m.group(0).rstrip("%").strip().rstrip(")").lstrip("(")
            .replace(",", ""))
    if re.fullmatch(r"0\d+", core):
        core = f"0.{core[1:]}"
    return float(core), core.replace(".", "")


def _sane_ratio(value: float, digits: str) -> Optional[float]:
    """A holding ratio in (0, 100]. A % cell above 100 lost its decimal
    point in the layout: three or four digits have ONE reading with two
    decimals (``2244%`` → 22.44, ``206%`` → 2.06); any other shape is
    unknown — never a wrong number, never 0."""
    if 0 < value <= 100:
        return value
    if value > 100 and len(digits) in (3, 4):
        return float(f"{digits[:-2]}.{digits[-2:]}")
    return None


def _is_name_text(cell: str) -> bool:
    compact = cell.replace(" ", "")
    return bool(_RE_NAME_TEXT.search(compact)) and not _RE_HEADER_LABEL.match(compact)


def _is_nature_cell(cell: str) -> bool:
    """A cell that is only a holder-nature word — ``其他``, ``法人`` (the
    wrapped tail of ``境内一般 法人``), or a nature chopped by a wrap
    (``境外法``): never a holder's name, never a continuation of one. A NAME
    with its nature stacked under it in the same cell (``深圳中电投资
    股份有限公司 境内法人`` — the narrower layout a page break leaves) is
    not a nature cell: the word alone is short, or the text opens with
    one. A name LINE that merely opens with such a word is no nature
    either (``证券投资基金``, ``保险产品``, ``社保基金四一三组合`` are wrapped
    pieces of a holder's name): the text must be a whole nature word or
    the chopped first line of one — and a bare ``基金`` is no chopped
    ``基金、理财产品等``: it is the last line of ``…证券投资`` + ``基金``, the
    most common wrapped holder name of the corpus."""
    compact = cell.replace(" ", "")
    if len(compact) <= 3 and _RE_NATURE_CELL.search(compact):
        return True
    if not compact or len(compact) > 12:
        return False
    if compact == "基金":
        return False
    return any(word.startswith(compact) and (
        len(word) == len(compact) or word[len(compact)] not in "、，,")
        for word in _NATURE_WORDS)


# the nature words a cell holds whole or as the chopped first line of a
# wrap (the _NATURE_HINT vocabulary, spaced out for the prefix test)
_NATURE_WORDS = (
    "境内国有法人", "国有法人", "境内非国有法人", "非国有法人", "境外非国有法人", "境内自然人",
    "境外自然人", "自然人", "境外法人", "境内法人", "境内一般法人", "一般法人", "其他",
    "基金、理财产品等", "基金、理财产品", "理财产品等", "理财产品", "资产管理",
    "资管计划", "信托", "保险", "银行", "券商", "证券公司", "私募", "公募",
    "QFII", "RQFII", "国家股", "国有股", "外资股", "外资股东",
)


def _spaced(word: str) -> str:
    """``境内法人`` → ``境\\s*内\\s*法\\s*人`` — a wrap may break the word
    anywhere (``境内非国有法`` + ``人`` on the next line of the cell)."""
    return r"\s*".join(re.escape(ch) for ch in word)


# a nature stacked UNDER a name inside one cell, at the cell's end: whole,
# chopped at the cell edge (``境内非国``), or the ``基金、理财产品等`` the
# narrow page-break layout prints without its column. ``理财产品`` alone is
# no nature here — it ends product names (``…人民币理财产品``): only the
# ``…等`` form and the comma-led one are one.
_RE_STACKED_NATURE = re.compile(
    "(?:" + "|".join(
        [_spaced("基金、理财产品") + r"\s*(?:等)?"]
        + [_spaced(w) for w in (
            "境内国有法人", "境内非国有法人", "境外非国有法人", "国有法人", "非国有法人", "境内自然人",
            "境外自然人", "自然人", "境外法人", "境内法人", "境内一般法人", "一般法人",
            "其他", "股东", "理财产品等", "境内非国")])
    + r")\s*$")


def _split_name_nature(text: str) -> Tuple[str, Optional[str]]:
    """(name, nature) of a name cell whose nature is stacked under the
    name (``智真国际有限公司 境外法人``, ``严居能 境内自然人``, ``淄博金石彭衡
    股权投资合伙企业（有限合伙） 境内非国有法 人``) — (the text, None) when
    the cell is one name. The name must keep a body of its own (two
    characters — a personal name)."""
    compact = text.strip()
    m = _RE_STACKED_NATURE.search(compact)
    if m and m.start() >= 2 and not _NATURE_HINT.fullmatch(compact.replace(" ", "")):
        return compact[: m.start()].strip(), m.group(0).replace(" ", "")
    return text, None


# a ``continued table`` label and a slogan banner a page break prints
# between the halves of ONE table (``续表``; two short slogans set wide
# apart on the banner line — ``国家环境友好企业   绿色低碳·中国水电铝``)
_RE_TABLE_GOES_ON = re.compile(r"(?:续表|附表)\s*\d*")
_RE_SLOGAN_BANNER = re.compile(
    r"[\u4e00-\u9fff·]{2,12}\s{6,}[\u4e00-\u9fff·]{2,16}")


def _is_page_furniture(text: str) -> bool:
    """A page number / folio / running footer a page break leaves between
    the rows of ONE table (``4``, ``~ 59 ~``, ``第 75页 共 83页``,
    ``中兴通讯股份有限公司二〇二〇年半年度报告全文``), the 续表 label of a
    table that goes on after it, the page's slogan banner, and a converter
    COMMENT line (the hybrid lane's provenance marker sits between two
    pages of ONE table — read as prose it ended the table at the page
    break, and every list that broke across a page kept only the rows
    before it; 2026-12-06) — a short prose line is not furniture."""
    stripped = text.strip()
    if (_RE_FOLIO.fullmatch(stripped) or _RE_TABLE_GOES_ON.fullmatch(stripped)
            or _RE_MD_COMMENT.match(stripped)):
        return True
    if _RE_SLOGAN_BANNER.fullmatch(stripped):
        return True
    return (len(re.sub(r"\s+", " ", stripped)) <= 60
            and bool(_RE_RUNNING_FOOTER.search(stripped))
            and "%" not in stripped and not re.search(r"\d,\d", stripped))


def _is_header_row(joined: str) -> bool:
    """A holder table's header row names the NAME column (股东名称 /
    持有人名称 — the vague ``持有`` + ``名称`` pair also names subsidiary
    and employee-plan tables, which are no holder lists)."""
    return bool(_RE_NAME_HEADER.search(joined))


def _row_line_cells(row: str) -> List[List[str]]:
    """One raw table row → each cell as its own lines (``<br>`` kept as the
    line break, whitespace dropped) — the per-DEPTH view of a row the
    bottom-lines read below needs."""
    text = row.strip()
    for noise in _MD_ROW_NOISE:
        text = text.replace(noise, "")
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [[re.sub(r"\s+", "", piece) for piece in cell.split("<br>")]
            for cell in text.split("|")]


def _row_depth_texts(row: str, depths: Tuple[int, ...] = (0, 1)) -> List[str]:
    """A multi-line row read by line DEPTH from its bottom: depth 0 joins
    every cell's last line, depth 1 its second-to-last, … — the lines ONE
    printed table row shares across the columns, recovered out of the
    block the converter fused them into (a note block stacked above the
    float table's header and heading arrives as one row whose bottom two
    lines are that header: ``…情况的说|明|…`` over ``股东|名称|前10名无限售条``)."""
    cells = _row_line_cells(row)
    return ["".join(lines[-1 - depth] for lines in cells if len(lines) > depth)
            for depth in depths]


def _is_holder_header(row: str) -> bool:
    """A holder table's header ROW (the raw md line): its joined text names
    the NAME column, spells the label interleaved
    (:data:`_RE_NAME_LABEL_PIECES`), or — a multi-line row a note block is
    fused into — spells it on the row's bottom lines. Where the scan meets
    one, a holder table starts."""
    stripped = row.strip()
    if not stripped.startswith("|"):
        return False
    joined = _joined(_row_cells(stripped))
    if _is_header_row(joined) or _RE_NAME_LABEL_PIECES.search(joined):
        return True
    if "<br>" not in stripped:
        return False
    return any(_RE_NAME_HEADER.search(text) or _RE_NAME_LABEL_PIECES.search(text)
               for text in _row_depth_texts(stripped))


def _is_note_fused(text: str) -> bool:
    """A row's joined text carries the note-row vocabulary — the note block
    the annual / semi-annual layouts print right above the float table's
    header, fused with it into one row by the converter."""
    return bool(_ROW_EXCLUDE.search(text))


# a column label the first line of a cell carries above the first holder's
# own value (the header printed INSIDE the first data row's cells)
_RE_COLUMN_LABEL = re.compile(r"名称|份额|比例|序号|数量|种类|持股|持有")


def _is_column_label(text: str) -> bool:
    return bool(text) and not re.search(r"\d", text) and (
        bool(_RE_HEADER_LABEL.match(text)) or bool(_RE_COLUMN_LABEL.search(text)))


def _fused_header_data_row(row: str) -> Optional[List[str]]:
    """The FIRST holder's row when the converter printed it UNDER the
    header's column labels inside the same cells (``序号`` over ``1``,
    ``持有人名称`` over ``罗乜宁``, ``持有份额（份）`` over ``2,180,000.00``):
    each cell minus its label line. None when the row's cells stack
    anything else — a plain header, or the PREVIOUS table's last holder
    fused with the next heading, whose value sits above the label pieces
    (never under a label) and which is that table's own row."""
    if "<br>" not in row:
        return None
    out: List[str] = []
    stripped_label = False
    for lines in _row_line_cells(row):
        if not lines:
            out.append("")
        elif len(lines) == 1:
            out.append(lines[0])
        elif not _is_column_label(lines[0]):
            return None
        else:
            stripped_label = True
            out.append(" ".join(lines[1:]))
    if not stripped_label:
        return None
    info = _row_info(_merge_split_numbers(out))
    return out if info.has_values and info.name_idx >= 0 else None


def _header_name_col(cells: List[str]) -> Optional[int]:
    """The index of the header row's NAME column (the cell naming it)."""
    return next((i for i, c in enumerate(cells) if "名称" in c), None)


def _start_name_col(row: str) -> Optional[int]:
    """The index of a table START row's NAME column — the column whose cell
    names it on its LAST line (a multi-line cell a note block is fused into
    names the column by the label under the note, not by the note text)."""
    return next((i for i, lines in enumerate(_row_line_cells(row))
                 if "名称" in lines[-1]), None)


def _heading_hits(cells: List[str]) -> int:
    """How much section-heading / column-header vocabulary a row carries:
    the next table's heading rendered as a table row is recognized by it
    even when chopped across cells (``前`` | ``10 名无限`` | ``售条件股东
    持股`` …) — counted on the row's joined text."""
    joined = _joined(cells)
    hits = sum(joined.count(word) for word in _HEADING_WORDS)
    return hits + 2 * len(_RE_HEADING_STOCK.findall(joined))


def _is_boundary_row(cells: List[str], joined: str, *, has_values: bool) -> bool:
    """A row that is the next table's header / heading — the current
    table's last row (sometimes fused with the previous holder's wrapped
    name tail). A row carrying holder numbers can only be that when the
    前10名 heading itself sits inside it: header-level remnants
    (股份数量 / 股份状态) are often interleaved into a table's first data
    row and must not end the list."""
    if has_values:
        return bool(_RE_HEADING_STOCK.search(joined)
                    or _RE_NAME_LABEL_PIECES.search(joined))
    return (_is_header_row(joined) or _RE_NAME_LABEL_PIECES.search(joined)
            or _heading_hits(cells) >= 2)


def _is_header_level(cells: List[str]) -> bool:
    """A numberless row made of column labels / heading fragments only:
    one level of a multi-level header (``|||持股数量|（%）|增减变动|``),
    never a holder's wrapped name."""
    if _heading_hits(cells) >= 1:
        return True
    for cell in cells:
        compact = cell.replace(" ", "")
        if not compact or _RE_SCRAP.fullmatch(compact):
            continue
        if not _RE_NAME_TEXT.search(compact):
            continue
        if not _RE_HEADER_LABEL.match(compact):
            return False
    return True


def _header_signature(text: str) -> Tuple[bool, bool]:
    """The list marks of a header text (a ratio / nature column, the float
    marks — each read in its cut / interleaved spelling too): a header
    repeated after a page break has the same signature as the table's own."""
    return (bool(_RE_FULL_MARK.search(text)),
            bool(_RE_FLOAT_MARK.search(text)) or "股份种类" in text)


def _boundary_pieces(cells: List[str]) -> List[str]:
    """Per column, the HOLDER text ahead of the heading inside a fused
    boundary row (``数证券投资基金 前10 名无限售条件股东持`` → the tail
    ``数证券投资基金``); [] when the row is heading only."""
    compact = [c.replace(" ", "") for c in cells]
    joined = "".join(compact)
    first = _RE_HEADING_START.search(joined)
    if not first or first.start() == 0:
        return []             # a heading only — no holder text ahead of it
    pieces: List[str] = []
    pos = 0
    started = False
    for cell in compact:
        end = pos + len(cell)
        if not started:
            if end > first.start():
                pieces.append(cell[: first.start() - pos].strip("、.．"))
                started = True
            else:
                pieces.append(cell)
        else:
            m = _RE_HEADING_START.search(cell)
            pieces.append(cell[: m.start()].strip("、.．") if m else "")
        pos = end
    while pieces and not pieces[-1]:
        pieces.pop()
    return pieces


def _note_row_tail(cells: List[str]) -> List[str]:
    """The holder text a NOTE row carries ahead of its heading — the last
    holder's wrapped name tail the conversion printed on the same row as
    the next heading, which it split column by column (``金`` ahead of
    ``前10名无限售条 | 件股东持股情 | 况（不含通过转融通出借…）``). [] for an
    ordinary note row: its label is one cell, however long, and whatever
    follows it is the row's own answer cells."""
    compact = [c.replace(" ", "") for c in cells]
    first = _RE_HEADING_START.search("".join(compact))
    if (not first or first.start() == 0 or first.start() > 12
            or not compact[0] or sum(1 for c in compact[1:] if c) < 2):
        return []
    tail = compact[0][: first.start()].strip("、.．")
    # the two-column note rows of the narrow quarterly layouts print the
    # heading INSIDE the name cell, right after the holder's tail
    # (``证券投资基金上述股东关联关系或一致行动的说``): the tail ends where
    # the heading starts
    head = _RE_NOTE_HEAD.search(tail)
    if head:
        tail = tail[: head.start()].strip("、.．")
    return [tail] if tail else []


# a note heading inside a fused cell (the words every holder-name note
# row of the two shareholder tables opens with)
_RE_NOTE_HEAD = re.compile(
    r"上述股东|前\s*0?\s*1?0\s*名|战略投资者|股东之间|关联关系|融资融券|回购专户|"
    r"委托[/／]?受托|表决权|股东总数|优先股股东|普通股股东和")

# a financial statement's title, and its column vocabulary (合并数 /
# 公司数 / 期末余额 …): no holder table carries either
_RE_STATEMENT_TITLE = re.compile(r"资产负债表|利润表|现金流量表|所有者权益变动表")
_RE_STATEMENT_HEAD = re.compile(
    r"合并数|公司数|期末余额|期初余额|本期发生额|上期发生额|年初余额|资产总计|"
    r"负债合计|所有者权益合计|流动资产合计")
# holder-shaped tables that are no top-10 list by their own header: the
# related-party transaction table (its rows carry a % too), the 董监高
# holdings table (a person's opening / closing holding counts)
_RE_OTHER_LIST = re.compile(
    r"关联交易|交易金额|交易价格|任职状态|期初持股|本期增持|本期减持|担保方|"
    r"担保金额|委托理财|募集资金")


def _table_kind(head_text: str, context: str, holders: List[_Holder]) -> int:
    """Which list a holder-shaped table is (``_KIND_*``). Only the two
    top-10 lists count. The FULL list's rows carry the 持股比例 (a % cell
    on most rows) and its header names 股东性质 / 比例 — the words may sit
    on either header level or be mangled (``持股数量（%）``, ``持股…例``);
    the FLOAT list never has a ratio column and says 无限售 / 股份种类 (in
    its header or the heading fused right above it). Every other
    股东名称 table of a report — the HK 《证券及期货条例》
    substantial-shareholder table, 限售股份变动, 董监高持股, 可转债持有人,
    优先股 — is no holder list; neither, by its own header, is the
    related-party transaction table (its rows carry a % too)."""
    around = context + head_text
    if (_RE_PREF.search(around) or "名优先股" in around or "可转债" in around
            or _RE_LOCKUP.search(head_text) or _RE_OTHER_LIST.search(head_text)):
        return _KIND_OTHER
    if _RE_SFO_HEAD.search(head_text) or _RE_SFO_TITLE.search(around):
        return _KIND_OTHER
    with_ratio = sum(1 for h in holders if h[3] is not None)
    if holders and with_ratio * 2 >= len(holders):
        return _KIND_FULL
    if _RE_FULL_MARK.search(head_text):
        return _KIND_FULL
    if (_RE_FLOAT_MARK.search(around) or "股份种类" in around
            or "普通股" in head_text or "外资股" in head_text):
        return _KIND_FLOAT
    return _KIND_OTHER


def _clean_piece(text: str) -> str:
    """A name cell as the registry keys it (artifacts stripped)."""
    return normalize_holder_name(text)


def _fold_brackets(text: str) -> str:
    """Full-width brackets folded to the ASCII ones (the registry's rule)."""
    return text.replace("（", "(").replace("）", ")")


# prose the narrow quarterly layouts print as the table's first row (the
# shareholder count: ``截至2023年9月30日`` | ``股东总数为`` | ``314,858户（`` |
# ``其中A股股东`` | ``314,551``) — never a holder
# prose that is no holder: the shareholder-count line, the 控股股东情况
# table's row (``泸州老窖集团有限责任公司 控股股东报告期内控股和参股的…``
# — a real name fused onto the heading, its percents stakes in OTHER
# listed companies), and a note heading that swallowed the name
_RE_PROSE_NAME = re.compile(r"^截至|^战略投资|股东总数|控股股东报告期")
# the debris the next section's heading leaves AHEAD of a name — the tail of
# a ``…情况（如有）`` heading and its footnote, printed on the row above the
# holder's first line (``（如有）（参见注 11）`` + ``中国五矿股份有限公``)
_RE_DEBRIS_PREFIX = re.compile(
    r"^(?:[(][^\w()\u4e00-\u9fff]{0,8}[)]|[(](?:如有|参见注\d{1,2})[)]|\s)+")
# the next section's NOTE HEADING fused onto a name's end (the last
# holder's wrapped tail and the heading printed on one row) — the name
# ends where it starts; none of these words sits inside a holder's name
_RE_NOTE_HEAD_FUSED = re.compile(
    r"上述股东|前\s*0?\s*1?0\s*名|战略投资|股东之间|关联关系|融资融券|表决权|"
    r"股东总数")


def _salvage_name(name: str) -> Optional[str]:
    """The holder's name as far as it can be trusted — None when the row
    is no holder. Heals two cuts the conversion leaves at a name's end (a
    lost bracket — ``中信泰富(中国投资有限公司`` → ``中信泰富(中国)有限公司``; a
    cut partnership — ``(有限合`` → ``(有限合伙)``); keeps the first holder of a
    cell that stacks two names, the second still carrying its printed rank
    (``…有限公司注3 4、中国工商银行…``); drops a bare corporate suffix and a
    name still visibly cut (an unclosed bracket, a dangling separator, a
    cut suffix). A name is never cut after a finished entity on grammar
    alone: ``中联重科股份有限公司回购专用证券账户`` and ``盛虹（苏州）集团有限公司``
    are one holder each. Prose (the shareholder-count line) is no holder;
    a heading's debris ahead of the name is cut off, and so is the next
    section's note heading fused onto the name's end (``…(有限合伙)战略投资
    者或一般法人因配售新股…``)."""
    if _RE_PROSE_NAME.search(name):
        return None
    name = _RE_DEBRIS_PREFIX.sub("", name, count=1)
    if not name:
        return None
    if _RE_BARE_SUFFIX.match(name):
        return None
    if name.endswith("(有限合"):
        name += "伙)"
    if name.count("(") > name.count(")"):
        name = _RE_LOST_BRACKET.sub(r"(\1)\2\3\4", name, count=1)
    name = _heal_cut_suffix(name)
    rank = next((m.start() for m in _RE_PACK_RANK.finditer(name)
                 if m.start() > 0), None)
    if rank is not None and _RE_CJK_HEAD.match(name):
        name = name[:rank]
    note = _RE_NOTE_HEAD_FUSED.search(name)
    if note and note.start() >= 2 and not _looks_incomplete(name[:note.start()]):
        name = name[:note.start()]
    if _looks_incomplete(name):
        return None
    return _clean_piece(name)


# the fragments a chopped heading / footnote leaves ON a holder's name —
# ahead of it (``股名`` / ``名`` of 股东名称, a share-class letter), behind it
# (``前10`` / ``前1`` of a 前10名 heading, ``股东名``), and a footnote's text
# fused after it (``注1：此数不包括…``)
_RE_DEBRIS_LEAD = re.compile(r"^(?:股名|名|[HA])")
_RE_DEBRIS_TRAIL = re.compile(r"(?:前\s*\d{0,2}|股东名)$")
_RE_FOOTNOTE_TEXT = re.compile(r"注\d{1,2}[：:].*$")


def _strip_name_debris(name: str, known: "_KnownNames") -> str:
    """A salvaged name without the heading / footnote debris fused onto it.
    A footnote's text goes unconditionally; a leading or trailing fragment
    goes only when what remains is a holder the registry knows whole — the
    fragment is debris exactly then (``股名秦英林``, ``陈发树前10``; never the
    first character of a name the registry does not vouch for)."""
    stripped = _RE_FOOTNOTE_TEXT.sub("", name).strip()
    name = stripped or name
    candidates: List[str] = []
    lead = _RE_DEBRIS_LEAD.match(name)
    for body in ([name] if lead is None else [name, name[lead.end():]]):
        trail = _RE_DEBRIS_TRAIL.search(body)
        if trail and len(body[:trail.start()]) >= 2:
            body = body[:trail.start()]
        if len(body) >= 2 and body != name:
            candidates.append(body)
    for cand in candidates:
        clean = _clean_piece(cand)
        if known.is_whole(clean):
            return clean
    return name


# a bracket the conversion lost right before a company form
_RE_LOST_BRACKET = re.compile(r"\(([^()]*?)(股份)?(有限)(责任)?(公司|合伙企业)")
# a corporate form the conversion cut at the name's end, and its one
# completion (``泸州市兴泸投资集团有限公`` → ``…有限公司``)
_RE_CUT_SUFFIX = re.compile(
    r"(?:股份|有限|份|有|股|责任公|份公|份有限|股份有|有限责|有限公)$")
_SUFFIX_HEALS = {
    "股份": "有限公司", "有限": "有限公司", "份": "有限公司",
    "有": "限公司", "股": "份有限公司",
    "责任公": "司", "份公": "司", "份有限": "份公司", "股份有": "限公司",
    "有限责": "任公司", "有限公": "司",
}
# where a trailing 股 is a share-class label the layout glued on
# (``－客户资金股``), not the start of 股份有限公司
_RE_CLASS_SCRAP = re.compile(r"(?:[A-H]|资金|客户|资本|自有|产品|账户)$")


def _heal_cut_suffix(name: str) -> str:
    """Complete a corporate form the conversion cut at the name's end —
    each cut has one completion, so the holder keeps its proper name
    (``…股份有限公`` → ``…股份有限公司``). A bare 有限 / 有 / 份 heals to
    the company form unless the name speaks of a partnership."""
    m = _RE_CUT_SUFFIX.search(name)
    if not m:
        return name
    form = m.group(0)
    if form == "股" and _RE_CLASS_SCRAP.search(name[: m.start()]):
        return name[: m.start()]     # a glued share-class label: cut off
    healed = _SUFFIX_HEALS[form]
    if form in ("股份", "有限", "份", "有") and "合伙" in name:
        healed = "合伙企业" if form in ("股份", "有限", "份") else "限合伙企业"
    return name + healed


def _looks_incomplete(name: str) -> bool:
    """A cleaned name that ends mid-word: an unclosed bracket / quote, a
    dangling separator, a cut corporate suffix."""
    return (name.count("(") > name.count(")")
            or name.count("“") > name.count("”")
            or bool(_RE_INCOMPLETE_NAME.search(name)))


def _looks_complete(name: str) -> bool:
    """A cleaned name that reads whole on its own (a legal-entity suffix,
    a closed bracket, a code tail, or a short personal name)."""
    return not _looks_incomplete(name) and (
        len(name) <= 4 or bool(_RE_COMPLETE_NAME.search(name)))


# -- wrapped-name placement ----------------------------------------------------
# A report's shareholder table arrives from the PDF converter in three
# layouts: one printed holder per row (every cell whole), a PACKED row (the
# rows of several holders stacked line by line inside one row — unpacked
# before the table grammar reads it), and — the narrow-column annual and
# quarterly reports — ONE VISUAL LINE PER ROW: a wrapped name is printed
# across several table rows, the holder's numbers sitting on one of them.
# The numberless rows between two value rows are then the TAIL of the
# holder before and the HEAD of the holder after, in print order
# (``智真国际有限公司`` | ``乌鲁木齐凤凰基石股权`` | ``投资管理有限合伙企业－…`` +
# shares). Where each line belongs is decided by :meth:`_HolderGrouper._verdict`:
#
#  · PRINT ORDER — a name that is still unfinished (a cut form, an open
#    bracket, a product tail cut mid-word) takes the next line as its tail;
#  · THE REGISTRY — a line that is the start of a KNOWN holder's name
#    (``中国建设银行`` of ``中国建设银行股份有限公司``) opens a holder of its
#    own, whatever the name before it looks like (:class:`_KnownNames`);
#  · a WHOLE, CLOSED name (a legal entity, a person) takes a line as its
#    tail only when the line is led by a connector / bracket, is a bare or
#    cut corporate suffix, or opens with one of the designations such a
#    name carries (``回购专用证券账户``) — every other line opens the next
#    holder. (The tie of two unreadable joins used to go to the tail: it
#    fused the next holder's first line onto 235 names, 2026-12-06.)
#
# A VALUE ROW is never placed by those rules: a row that carries numbers of
# its own continues the holder before it only on evidence that it is the
# SAME holding (:meth:`_HolderGrouper._runs_on`) — its count repeats or
# completes the holder's, or its name line is a plain continuation piece of
# a cut name and opens no holder of its own. A value row with another
# count is another holder, whatever the name before it looks like; a name
# cell that holds the previous holder's closing tail AND the next holder's
# head (the first row after a page break, the 4-characters-per-line annual
# layout) is split between the two (:func:`_split_runon`). And a printed
# rank above the current holder's makes the line the next holder's first
# one whatever it reads. (A cut name used to take the next value row
# unconditionally — 12 lists lost a position on 2026-12-06, among them a
# 130,000,000-share holder; the ETF reports' feeder-fund row, ``-`` in the
# 序号 column, overwrote holder #10's count in ~40 lists.)
#
# The vocabulary below is the corpus's own (2026-12-06 study of the stored
# names): what a product tail may end with, what a CONTINUATION line opens
# with (generic product / account / institution words — no holder's name
# starts with them), what a new holder's first line carries (a corporate or
# institution word within its first characters).

# the endings of a connector-led product / account tail of a holder name
# (2026-12-06: 基金 2,175 rows, 计划 502, 产品 308, 资金 261, 分红 94,
# 组合 61, 专户 35 …). ``沪`` / ``深`` close an account code (``CT001沪``),
# never a word (``华泰柏瑞沪`` is cut); a bare digit run closes nothing
# (``沪深300`` / ``中证500`` are cut index codes) — a NUMBERED product does
# (``传统2`` / ``月月利1号``).
_RE_PRODUCT_END = re.compile(
    r"(?:基金|计划|产品|资金|分红|组合|专户|账户|银行|信托|保险|传统|自主|万能|"
    r"年金|公司|号|基金会|[A-Za-z)）])$|(?<=[A-Za-z0-9])[沪深]$")
_RE_NUMBERED_PRODUCT = re.compile(
    r"(?:产品|传统|分红|万能|保险|险|基金|计划|策略|组合)[一二三四五六七八九十0-9]{1,3}$")


def _product_cut(name: str) -> bool:
    """A holder name whose connector-led product / account tail is cut
    mid-word (``…－景顺长城新``): its last segment ends with none of the
    words such a tail ends with."""
    if "－" not in name:
        return False
    seg = name.rsplit("－", 1)[1]
    return bool(seg) and not (_RE_PRODUCT_END.search(seg)
                              or _RE_NUMBERED_PRODUCT.search(seg))


def _name_finished(name: str) -> bool:
    """A holder name that is whole as far as the grammar can tell: not
    visibly cut, its product tail not cut mid-word."""
    return bool(name) and not _looks_incomplete(name) and not _product_cut(name)


# a line that ENDS in a closed legal entity — a whole holder by itself
_RE_FORM_TAIL = re.compile(r"(?:公司|合伙企业(?:[(]有限合伙[)])?|企业|[)）])$")
# the words a CONTINUATION line opens with — generic product / account /
# institution words: no holder's name starts with them
_RE_GENERIC_HEAD = re.compile(
    r"^(?:管理|营销|联接|交易|开放|封闭|证券|投资|基金|理财|保险|普通|分红|个人|"
    r"发起|增强|指数|股票|债券|混合|货币|策略|价值|成长|精选|优选|稳健|灵活|配置|"
    r"多元|平衡|养老|目标|持有|资产|资本|信托|银行|中证|国证|上证|深证|沪深|全指|"
    r"标普|客户|自有|传统|万能|回购|融券|破产|转融通|约定购回|分行|支行|分公司|"
    r"及其|工会|私募|公募|[品券型数式业资])")
# the last character of a product word the narrow tables print alone on a
# line (``…证券投资基`` over ``金``, ``…投资基`` over ``金 中国铁建…``): a
# continuation piece by itself — a whole line of one of these characters is
# never a holder's first line
_RE_SINGLE_TAIL = re.compile(r"[金券品型司伙份]")
# the product words inside the first characters of a line (基金 / 证券
# lead a line as generic words — ``证券投资基金`` — and sit inside fund
# companies' names — ``中信建投证券…``: they are no product evidence here)
_RE_PRODUCT_WORD = re.compile(
    r"联接|交易|开放|封闭|理财|分红|发起|增强|指数|股票|债券|混合|货币|"
    r"价值|成长|精选|优选|稳健|灵活|配置|多元|平衡|养老|目标|持股|中证|国证|上证|"
    r"深证|沪深|全指|标普")
# the corporate / institution words a new holder's first line carries
_RE_HEAD_FORM = re.compile(
    r"公司|股份|有限|集团|企业|合伙|银行|保险|信托|证券|基金|年金|养老保险|社保|"
    r"结算|汇金|控股|资产")
_RE_INSTITUTION_HEAD = re.compile(r"^(?:中国|香港|中央|国家|全国|基本)")
# an index name's ``证券公司`` is a fund's index, not a corporate form
_RE_INDEX_WORD = re.compile(r"中证|国证|上证|深证|沪深|全指|标普|证券公司")
# a product remnant a single char ahead of its own connector / bracket
# (``品－005L``): never the first line of a holder
_RE_TAIL_SOON = re.compile(r"^.[－—–\-·(\[【]")
# a line opening with the TAIL of a corporate form (``份有限公司`` /
# ``伙企业`` / ``限公司``) or made of its last char alone (``司``): the
# continuation of a name, never the start of one
_RE_SUFFIX_TAIL = re.compile(
    r"^(?:份|股份|有限|限责任|责任|公司|合伙|伙企业|限公司|任公司|团)|^司$")
# the designations that follow a WHOLE legal entity inside one holder name
# with no connector — the corpus's own vocabulary (2026-12-06: a branch, a
# province / city company, a buyback / margin / bankruptcy-estate account,
# an annuity plan, a concert party, a labour union)
_PROVINCES = (
    "北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|"
    "河南|湖北|湖南|广东|海南|四川|贵州|云南|陕西|甘肃|青海|台湾|内蒙古|广西|西藏|"
    "宁夏|新疆|香港|澳门")
_RE_KNOWN_TAIL = re.compile(
    r"^(?:分行|支行|分公司|分店|营业部|办事处|分部|(?:企业|职业)年金计划|"
    r"及其一致行动人|工会委员会|(?:破产企业财产处置|回购|融券|转融通出借|"
    r"约定购回式证券交易|证券出借|约定购回)[^－]{0,10}(?:账户|专户)|"
    r"长期服务计划|员工持股计划|分红产品|"
    r"第[一二三四五六七八九十〇零百]{1,5}(?:研究所|研究院|设计院|工厂)|"
    r"(?:" + _PROVINCES + r")(?:省|市|自治区)?(?:公司|分公司|分行))")

# the shortest line the registry may vouch for (``中国工商`` opens
# ``中国工商银行股份有限公司``; two / three chars only as a whole known name —
# a person's)
_KNOWN_MIN = 4
# the longest known name a line may run on from (``…有限公司`` + its next
# line printed in one cell)
_KNOWN_MAX = 60


class _KnownNames:
    """The holder names the registry already holds — the evidence a wrapped
    line OPENS a holder: a line that is the start of a known holder's name
    (``中国建设银行`` of ``中国建设银行股份有限公司``), or a known whole name
    running on into its own next line, is never the tail of the holder
    printed before it. Empty registry (a first build, the unit tests): no
    line is vouched for and the grammar alone decides."""

    __slots__ = ("names", "prefixes")

    def __init__(self, names: Iterable[str] = ()) -> None:
        clean = [n for n in names if n]
        self.names = frozenset(clean)
        self.prefixes = frozenset(
            n[:i] for n in clean for i in range(_KNOWN_MIN, len(n)))

    def opens(self, text: str) -> bool:
        """``text`` starts a known holder's name, or is one that runs on."""
        if not text:
            return False
        if len(text) < _KNOWN_MIN:
            return len(text) >= 2 and text in self.names
        if self.is_whole(text) or text in self.prefixes:
            return True
        # a known name running on into its own next line — never when the
        # rest opens with a connector (``工商银行－…`` continues a product
        # tail, it does not run on from a holder called ``工商银行``)
        return any(text[:i] in self.names
                   and not _RE_TAIL_LED.match(text[i:])
                   for i in range(min(len(text), _KNOWN_MAX), _KNOWN_MIN - 1, -1))

    def is_whole(self, text: str) -> bool:
        """``text`` IS a known holder's whole name."""
        return bool(text) and text in self.names

    def is_cut_prefix(self, text: str) -> bool:
        """``text`` is the printed PREFIX of a known holder's name and no
        whole name itself (``HKSCC NOMINEES`` of ``HKSCC NOMINEES LIMITED``)."""
        return bool(text) and text in self.prefixes and text not in self.names


def _bracket_runon(name: str) -> bool:
    """A name that closes a bracket but has not reached its corporate form
    (``盛虹(苏州)``, ``贵州茅台酒厂(集团)``): the form is still to come —
    ``集团有限公司`` / ``技术开发有限公司`` run on, they open no holder."""
    if not name.endswith(")"):
        return False
    return not _RE_HEAD_FORM.search(name[: name.rindex("(")])


def _may_open(frag: str) -> bool:
    """A wrapped line that may open a holder AT ALL — the registry's vouch
    counts only within these bounds: not connector-led, not a corporate
    suffix tail, not a product remnant (a generic-led line, a product word
    in its first characters, a digit-led index code — ``300交易型开放式指数
    证券投资基金`` is the tail of ``…－华泰柏瑞沪深``, whatever name it
    matches)."""
    if (not frag or _RE_TAIL_LED.match(frag) or _RE_SUFFIX_TAIL.match(frag)
            or _RE_BARE_SUFFIX.match(frag) or _RE_TAIL_SOON.match(frag)
            or _RE_GENERIC_HEAD.match(frag) or frag[0].isdigit()):
        return False
    if _RE_INSTITUTION_HEAD.match(frag):
        return True
    return not (_RE_PRODUCT_WORD.search(frag[:6])
                or _RE_INDEX_WORD.search(frag[:12]))


def _rule_head(frag: str) -> bool:
    """A wrapped line that opens a holder by its OWN words (:func:`_may_open`
    holds) and carries a corporate / institution form in its first
    characters."""
    if not _may_open(frag):
        return False
    return bool(_RE_HEAD_FORM.search(frag[:12]))


def _needs_head(next_name: str) -> bool:
    """The next value row's name cannot stand alone — it opens with a
    connector / bracket or with a corporate suffix (whole or cut): its
    head is among the pending lines."""
    return bool(
        next_name[0] in "－—–-·("
        or _RE_BARE_SUFFIX.match(next_name)
        or _RE_SUFFIX_TAIL.match(next_name))


def _continuation_piece(text: str, known: "_KnownNames") -> bool:
    """A printed name line that CONTINUES the name before it: connector- or
    bracket-led, a corporate suffix (whole or cut), a generic product word,
    or — vouched by neither the registry nor its own words — a product
    remnant (``深300交易型`` / ``品－005L``)."""
    if not text:
        return True
    if _RE_SINGLE_TAIL.fullmatch(text):
        return True
    return bool(
        _RE_TAIL_LED.match(text) or _RE_SUFFIX_TAIL.match(text)
        or _RE_BARE_SUFFIX.match(text) or _RE_GENERIC_HEAD.match(text)
        or (not _may_open(text) and not known.opens(text)))


# -- two-block names -----------------------------------------------------------
# The narrow float lists of some annual reports print a holder's name in TWO
# side-by-side text blocks, and the converter emits each block as a cell:
#   ``长江养老保险股 铜陵有色员工持`` | ``份有限公司－ 股计划``
# is the 2×2 grid of ``长江养老保险股份有限公司－铜陵有色员工持股计划``
# read block by block. Read line by line (grid row-major — the NATURAL
# order: left piece, right piece, left piece …) it is the name itself. Which
# reading is right is decided by the registry: among the readings that keep
# each block's piece order, the one that is a known holder's name (or its
# printed prefix) wins; the natural order breaks a tie; nothing vouched
# leaves the row-major text as it stands.

def _interleavings(left: int, right: int) -> List[Tuple[bool, ...]]:
    """Every reading order of ``left`` + ``right`` pieces that keeps each
    block's own order — True = take the next left piece."""
    out: List[Tuple[bool, ...]] = []

    def walk(taken_l: int, taken_r: int, path: List[bool]) -> None:
        if taken_l == left and taken_r == right:
            out.append(tuple(path))
            return
        if taken_l < left:
            walk(taken_l + 1, taken_r, path + [True])
        if taken_r < right:
            walk(taken_l, taken_r + 1, path + [False])

    walk(0, 0, [])
    return out


def _natural_reading(left: int, right: int) -> Tuple[bool, ...]:
    """Grid row-major: a left piece, then a right piece, until one block
    runs out — the remaining pieces follow."""
    order: List[bool] = []
    taken_l = taken_r = 0
    while taken_l < left or taken_r < right:
        if taken_l < left:
            order.append(True)
            taken_l += 1
        if taken_r < right:
            order.append(False)
            taken_r += 1
    return tuple(order)


def _deinterleave_cells(cells: List[str], known: "_KnownNames") -> List[str]:
    """A row whose name text sits in two cells as two blocks of a name
    printed side by side (:mod:`two-block names`) with its blocks read line
    by line — the name in the first cell, the second emptied; the cells
    unchanged for every other row (a single name cell, a nature / number /
    class-label cell after it, a first block that is a whole known name of
    its own, Latin names, more than seven pieces) or when no reading beats
    the row-major one."""
    name_idx = next(
        (i for i, c in enumerate(cells)
         if c and _is_name_text(c) and not _is_nature_cell(c)), None)
    if (name_idx is None or name_idx + 1 >= len(cells)
            or " " not in cells[name_idx]):
        return cells
    second = cells[name_idx + 1]
    if (not second or not _is_name_text(second) or _is_nature_cell(second)
            or _RE_CLASS_LABEL.match(second.replace(" ", ""))
            or _is_number_cell(second)):
        return cells
    left, right = cells[name_idx].split(), second.split()
    if (len(right) > len(left) or len(left) + len(right) > 7
            or any(not _RE_CJK_HEAD.search(p) for p in left + right)):
        return cells
    # the first block already reads as a whole known name: the row prints a
    # wrapped name and a second column, not two blocks of one name
    if known.is_whole("".join(left)):
        return cells
    pieces = (left, right)
    row_major = tuple([True] * len(left) + [False] * len(right))
    natural = _natural_reading(len(left), len(right))
    best_order, best_rank = row_major, (-1, 0)
    texts: Dict[Tuple[bool, ...], str] = {}
    for order in _interleavings(len(left), len(right)):
        pos = [0, 0]
        parts: List[str] = []
        for take_left in order:
            block = 0 if take_left else 1
            parts.append(pieces[block][pos[block]])
            pos[block] += 1
        text = texts.setdefault(order, _clean_piece("".join(parts)))
        if _RE_TAIL_LED.match(text) or _RE_SUFFIX_TAIL.match(text):
            continue        # a reading that opens with a tail piece
        score = 3 if known.is_whole(text) else 2 if known.opens(text) else 0
        # nothing vouched never replaces the row-major text
        rank = (score, 1 if order == natural else 0) if score else (-1, 0)
        if order == row_major or rank > best_rank:
            best_order, best_rank = order, rank
    if best_order == row_major:
        return cells
    out = list(cells)
    out[name_idx] = texts[best_order]
    out[name_idx + 1] = ""
    return out


# a closed legal entity running on into its connector-led product tail
# (``招商银行股份有限公司－兴全合润…``, ``诺德基金－申万宏源…``): the text
# after a split's cut point is a whole holder of its own
_RE_ENTITY_CONNECTOR = re.compile(
    r"(?:公司|银行|集团|企业|合伙企业(?:[(][^)]*[)])?|基金|保险|信托|证券|"
    r"资管|年金|商行|中心)[－]")
# a split's head that ends in a closed legal entity
_RE_HEAD_ENTITY_END = re.compile(
    r"(?:公司|合伙企业(?:[(]有限合伙[)])?|企业|银行|集团|商行)$")


def _head_opens(head: str, known: "_KnownNames", next_frag: str = "",
                next_name: Optional[str] = None) -> bool:
    """The text after a split's cut point OPENS a holder of its own: the
    registry vouches for it; or it reads as one by its own words — a closed
    legal entity, such an entity with its connector-led product tail, a cut
    corporate form (``中国工商银行股份有限`` over ``公司－华商新趋势…``), or a
    whole name ending (``全国社保基金四一八组合``). A product remnant, a bare
    designation, a corporate form alone (``集团有限公司`` — a name runs on
    into it) and a connector-led tail never do."""
    if len(head) < 2 or not _may_open(head) or _RE_FORM_RUNON.match(head):
        return False
    if known.opens(head):
        return True
    if (_RE_HEAD_ENTITY_END.search(head)
            or _RE_ENTITY_CONNECTOR.search(head)):
        return True
    if not _rule_head(head):
        return False
    if _looks_incomplete(head):
        # a cut corporate form: the next line completes it, or it is long
        # enough to be no tail piece of a product name
        return bool(
            len(head) >= 6
            or _RE_BARE_SUFFIX.match(next_frag) or _RE_SUFFIX_LED.match(next_frag)
            or (next_name and (_RE_BARE_SUFFIX.match(next_name)
                               or _RE_SUFFIX_LED.match(next_name)
                               or _RE_SUFFIX_TAIL.match(next_name))))
    return _looks_complete(head) and not _product_cut(head)


def _split_runon(text: str, name: str, known: "_KnownNames", next_frag: str = "",
                 next_name: Optional[str] = None
                 ) -> Optional[Tuple[str, str]]:
    """(tail, head) when ``text`` CLOSES the unfinished name before it and
    runs on into the NEXT holder's name — the page-break and narrow-column
    layouts print the two in one cell (``蓝筹精选混合型证券投资基金`` +
    ``招商银行股份有限公司－兴全合润…`` on the first row after the break;
    ``基金`` + ``中国铁建投资集团有限公司``; ``品`` + ``工银瑞信基金－…``).
    The cut is the EARLIEST one that leaves ``name + tail`` whole, makes the
    tail a CONTINUATION piece (product / suffix / connector-led, or the piece
    that closes the name's open bracket — never a bracketed head of its own
    like ``山东省(叁号)``) and opens a holder (:func:`_head_opens`); None
    when the text is one or the other, or when the name before is whole."""
    if len(text) < 4 or not name or _name_finished(name):
        return None
    open_bracket = name.count("(") > name.count(")")
    for cut in range(1, len(text) - 1):
        tail, head = text[:cut], text[cut:]
        if not _name_finished(name + tail):
            continue
        if not (_continuation_piece(tail, known) or open_bracket):
            continue
        if _head_opens(head, known, next_frag, next_name):
            return tail, head
    return None


def _expand_fused_cells(cells: List[str]) -> List[str]:
    """Split a cell that holds name + nature + ratio + count back into
    columns (the PDF collapsed them into one cell). A number cell of the
    float list that carries its two neighbours — ``328,394,081 人民币普通股
    328,394,081`` (count, class, count): the page-break layout of the
    quarterly reports prints a holder's row as two fused cells — splits
    into the three columns as well: the row then reads as the value row
    of its own holder instead of a nameless remnant."""
    out: List[str] = []
    for cell in cells:
        m = _RE_FUSED_CELL.match(cell)
        if m and m.group("head").strip():
            out.append(m.group("head").strip())
            if m.group("nature"):
                out.append(m.group("nature"))
            out.append(m.group("ratio").replace(" ", ""))
            if m.group("count"):
                out.append(m.group("count"))
            continue
        parts = cell.split()
        if (len(parts) == 3 and _RE_COUNT_PIECE.fullmatch(parts[0])
                and _RE_COUNT_PIECE.fullmatch(parts[2])
                and not re.search(r"\d", parts[1])):
            out.extend(parts)
        else:
            out.append(cell)
    return out


# -- packed rows --------------------------------------------------------------
# pymupdf4llm sometimes prints SEVERAL holders' rows of one table as ONE
# markdown row: every cell stacks its holders' values line by line —
#   ``湖南兴湘<br>…<br>公司<br>长沙中联<br>…`` | ``国有法人<br>境内非国有法人``
#   | ``14.48%<br>7.86%`` | ``1,256,337,0<br>46<br>682,201,86<br>4``
# The row is unpacked into one plain row per holder BEFORE the table
# grammar reads it; a row whose names cannot be cut with confidence is
# left as it is.
_MAX_PACKED = 4
_RE_PCT_TOKEN = re.compile(r"\(?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?\s?%")
_RE_COUNT_PIECE = re.compile(r"\(?-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?$")
# a count cut at its line wrap inside a comma group (``1,256,337,0``)
_RE_CUT_COUNT = re.compile(r",\d{0,2}$")
# a name's entity ending — where the next packed holder's name may start
_RE_ENTITY_END = re.compile(
    r"(?:管理|营销)?(?:股份)?(?:有限)?(?:责任)?(?:公司|合伙企业(?:[(]有限合伙[)])?"
    r"|合伙企业)"
    r"|[)]|持股计划|一致行动人|基金|组合|计划|产品|银行|中心|大学|学院|医院"
    r"|工厂|研究所|研究院|事务所|合作社|商行|信托|协会|企业")
# the endings that CLOSE a legal entity — a company, a partnership, a
# bracket: the only ones a name is ever cut after (``银行`` / ``基金`` /
# ``信托`` sit inside names as readily as at their end)
_RE_ENTITY_CLOSED_END = re.compile(
    r"(?:管理|营销)?(?:股份)?(?:有限)?(?:责任)?(?:公司|合伙企业(?:[(]有限合伙[)])?"
    r"|合伙企业)|[)]")
# the name running on past a closed entity into its own company form
# (``盛虹（苏州）`` + ``集团有限公司``, ``中信泰富（中国）`` + ``投资有限公司``,
# ``大学`` + ``资产经营有限公司``): never the next name's start
_RE_FORM_RUNON = re.compile(
    r"(?:投资|资产|资本|管理|营销|控股|实业|经营|集团)*(?:股份)?(?:有限)?(?:责任)?"
    r"(?:公司|合伙企业(?:[(]有限合伙[)])?|企业|集团)")
# what never follows a name's end — the name runs on into an account /
# product tail, a bracket, a connector or a numeral
_RE_NAME_RUNS_ON = re.compile(
    r"[－—–\-·(\[【及与和等，,、；;：:．.一二三四五六七八九十百千0-9]")
# a printed rank opening a packed holder's name inside the stacked cell
_RE_PACK_RANK = re.compile(
    r"(?<![\d,.])(?:[1-9]|1[0-2])\s?[、.．](?=[\u4e00-\u9fffA-Za-z(])")
# the footnote a packed name may open with (``注3 4、中国工商银行…``)
_RE_LEAD_FOOTNOTE = re.compile(r"^(?:注\d{1,2}\s*)+")


def _join_name_pieces(pieces: List[str]) -> str:
    """Name lines joined as one name — no space next to CJK / full-width
    text, one between Latin words (the registry's own rule)."""
    text = " ".join(p for p in pieces if p)
    text = re.sub(
        r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+"
        r"|\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _stack_counts(tokens: List[str]) -> Optional[List[str]]:
    """The counts a stacked number cell holds — one per packed holder, a
    count cut at its line wrap (``1,256,337,0`` + ``46``) rejoined — or
    None when the pieces do not regroup into whole counts."""
    pieces: List[str] = []
    for token in tokens:
        pieces.extend(token.split())
    counts: List[str] = []
    for piece in pieces:
        if counts and _RE_CUT_COUNT.search(counts[-1]):
            counts[-1] += piece
        else:
            counts.append(piece)
    if not counts or not all(_RE_COUNT_PIECE.fullmatch(c) for c in counts):
        return None
    return counts


def _stack_natures(tokens: List[str]) -> List[str]:
    """The natures a stacked nature cell holds (a nature wraps over two
    lines too — ``境内非国`` + ``有法人``); [] unless the cell is all
    natures."""
    natures: List[str] = []
    buf = ""
    for token in tokens:
        if not token:
            continue
        buf += token.replace(" ", "")
        if _NATURE_HINT.fullmatch(buf):
            natures.append(buf)
            buf = ""
    return natures if not buf else []


def _next_entity_end(text: str, pos: int, *, closed_only: bool = False
                     ) -> Optional[int]:
    """Where a name of the stacked cell ends on or after ``pos``: the end
    of an entity ending that the name does not run on from — consecutive
    endings joined (``银行`` + ``股份有限公司``), an ending the name runs on
    from into its own company form skipped (``盛虹（苏州）`` + ``集团有限
    公司``). ``closed_only`` counts the endings that close a legal entity
    alone. None when none is left."""
    endings = _RE_ENTITY_CLOSED_END if closed_only else _RE_ENTITY_END
    for m in endings.finditer(text, pos):
        end = m.end()
        while True:
            more = endings.match(text, end)
            if not more:
                break
            end = more.end()
        if end >= len(text):
            return None
        if (_RE_NAME_RUNS_ON.match(text, end)
                or _RE_FORM_RUNON.match(text, end)):
            continue
        return end
    return None


def _cut_packed_name(tokens: List[str], k: int) -> Optional[Tuple[List[str], List[str]]]:
    """(names, natures) of a stacked name cell: the k names one per line
    (the line-wise layout — ``谭瑞清`` over ``国泰君安证券股份有限公司``),
    else cut at the printed rank prefixes (``…8、中国银行…``) or at entity
    endings, the natures stacked inside the cell taken out — or None when
    the names cannot be cut with confidence."""
    kept: List[str] = []
    natures: List[str] = []
    buf = ""
    for token in tokens:
        cand = (buf + token).replace(" ", "")
        if _NATURE_HINT.fullmatch(cand):
            natures.append(cand)
            buf = ""
        elif len(cand) <= 8 and _RE_NATURE_HEAD.match(cand):
            buf = cand         # a nature's first line (``境内非国``)
        else:
            kept.append(buf + token)
            buf = ""
    if buf:
        kept.append(buf)
    # the line-wise layout — the k names stand one per line (``谭瑞清``
    # over ``国泰君安证券股份有限公司``): each line is already a whole
    # name, and a person's name carries no entity ending for the cut below
    if len(kept) == k and all(
            len(x.strip()) >= 2 and _RE_NAME_TEXT.search(x)
            and not _RE_BARE_SUFFIX.match(x.strip())
            and not _looks_incomplete(_clean_piece(x)) for x in kept):
        return [x.strip() for x in kept], natures
    text = _fold_brackets(_join_name_pieces(kept))
    # the cuts, left to right: a printed rank prefix when one is left
    # (the strongest boundary), else the next entity ending
    cuts: List[int] = []
    pos = 0
    for _ in range(k - 1):
        rank_at = next((m.start() for m in _RE_PACK_RANK.finditer(text, pos)
                        if m.start() > pos), None)
        end_at = _next_entity_end(text, pos)
        if rank_at is not None:
            cut = rank_at
        elif end_at is not None:
            cut = end_at
        else:
            return None
        cuts.append(cut)
        pos = cut
    bounds = [0] + cuts + [len(text)]
    names = [_RE_LEAD_FOOTNOTE.sub("", text[a:b]).strip("、.． ")
             for a, b in zip(bounds, bounds[1:])]
    if any(len(n) < 2 for n in names):
        return None
    return names, natures


def _unpack_packed_row(line: str) -> List[str]:
    """One raw table row → one plain row per packed holder, or ``[line]``
    when the row holds a single holder or its names cannot be cut. A
    packed row is one whose ratio cell stacks k ≥ 2 percent values, one
    line per holder; every other column hands holder i its i-th count /
    label when the column stacks exactly k of them, else nothing."""
    if "<br>" not in line:
        return [line]
    text = line
    for noise in _MD_ROW_NOISE:
        text = text.replace(noise, "")
    cells = _split_cells(text)
    stacks = [[t.strip() for t in c.split("<br>")] for c in cells]
    kinds = [len(t) for t in stacks
             if len(t) >= 2 and all(_RE_PCT_TOKEN.fullmatch(x) for x in t)]
    if not kinds or kinds != [max(kinds)] * len(kinds) or max(kinds) > _MAX_PACKED:
        return [line]
    k = max(kinds)
    name_idx = next((i for i, t in enumerate(stacks)
                     if any(_is_name_text(x) for x in t)), -1)
    if name_idx < 0:
        return [line]
    cut = _cut_packed_name(stacks[name_idx], k)
    if cut is None:
        return [line]
    names, inner_natures = cut
    rows: List[List[str]] = [[] for _ in range(k)]
    for col, tokens in enumerate(stacks):
        if col == name_idx:
            for idx, name in enumerate(names):
                rows[idx].append(name)
                if len(inner_natures) == k:
                    rows[idx].append(inner_natures[idx])
            continue
        natures = _stack_natures(tokens)
        if natures and len(natures) == k:
            for idx in range(k):
                rows[idx].append(natures[idx])
            continue
        counts = _stack_counts(tokens)
        for idx in range(k):
            if counts is not None and len(counts) == k:
                rows[idx].append(counts[idx])
            elif len(tokens) == k:
                rows[idx].append(tokens[idx])
            else:
                rows[idx].append("")
    return ["|" + "|".join(r) + "|" for r in rows]


# -- picture-text tables -------------------------------------------------------
# A quarterly report prints its shareholder table as a PICTURE: the converter
# emits the whole block as ONE paragraph whose ``<br>``-separated pieces are
# the table's printed lines, the cells separated by spaces only
# (``华润医药控股有限公司 国有法人 63.60%  622,569,569``). The block is read
# back into pipe rows — the header row, then ONE row per holder with the
# name lines the print scattered around its value line assembled — and the
# ordinary table grammar parses those. (2026-12-06: 6 stock reports of the
# corpus carry one; their full lists were lost or read as scraps.)
#
# A holder's NAME is printed on as many lines as its narrow column needs, and
# where those lines sit around the value line depends on the template:
#   · top-aligned — the value line opens with the name, a cut name / nature
#     continues on the lines right below it (``…－武汉国恒科 境内非国有
#     19.00% …`` / ``技投资基金合伙企业（有限合伙） 法人``);
#   · centred — the value line is the middle line of the cell: as many name
#     lines above it as below (``摩根士丹利投资管理公司－摩根士丹`` /
#     ``境外法人 1.38% …`` / ``利中国 A 股基金``), one line of it on the value
#     line when the count is odd (``宁波梅山保税港`` / ``区瑞庭投资有限 …`` /
#     ``公司``);
#   · below — a one-line name printed on the line UNDER its value line
#     (``境内非国有 0.97% …`` / ``全国社保基金一一四组合`` / ``法人``).
# The lines between two value lines are split between the holder before and
# the one after by :meth:`_PictureTextTable._split_between`.
_RE_PIC_HEADER_FULL = re.compile(r"股东名称\s*股东性质\s*持股比例")
_RE_PIC_HEADER_FLOAT = re.compile(r"股东名称\s*持有无限售(?:条件)?股份数量")
# a heading / header / note line of the block (no holder on it)
_RE_PIC_HEADING = re.compile(
    r"前\s*\d+\s*名|持股情况|质押或冻结|的股份数量|股份状态|股东总数|报告期末|表决权|"
    r"股份种类$|^\s*数量\s*$|上述|说明|关联关系|一致行动|战略投资|融资融券|约定购回")
# a header level the print chopped line by line (``件的股份数量 数量`` /
# ``通股数量 情况``): column vocabulary only — read before the first holder
# line, where no wrapped name tail of one character (``份``) can meet it
_RE_PIC_LABEL = re.compile(
    r"^(?:报告期末|优先股|普通股|无限售|有限售|持有|被持有|持有人|股东|股份|份额|持股|"
    r"名称|性质|比例|数量|状态|种类|情况|期内|期末|增减|变动|质押|冻结|标记|恢复|如有|"
    r"总数|序号|排名|单位|项目|或|的|及|数|量|户|股|份|件|通|普|售|条|东|称|质|例|种|类|"
    r"（|）|\(|\)|\s)+$")
_RE_PIC_PCT = re.compile(r"^\d+(?:\.\d+)?%$")
# a holder NATURE word or the piece a wrap cut it into (``境内非国有`` / ``法人``)
_RE_PIC_NATURE = re.compile(
    r"^(?:境内非国有法人|境内非国有|国有法人|非国有法人|境外非国有法人|境外法人|境内法人|"
    r"境内一般法人|一般法人|境内自然人|境外自然人|自然人|法人|其他|基金、理财产品等|"
    r"基金、理财产品|理财产品等?|外资股东)$")
# a WHOLE nature word (the rest of the vocabulary is a cut piece of one)
_RE_PIC_NATURE_WHOLE = re.compile(
    r"^(?:境内非国有法人|国有法人|非国有法人|境外非国有法人|境外法人|境内法人|"
    r"境内一般法人|一般法人|境内自然人|境外自然人|自然人|其他|基金、理财产品等|外资股东)$")
# a HOLDING as the float list prints it (a bare small number is a digit run of
# a name — ``1 号私`` — or a pledge flag)
_RE_PIC_COUNT = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d{6,})$")
# a count, a cut count, a dash cell, a pledge flag, or a share-class label
_RE_PIC_NUM = re.compile(
    r"^(?:\(?\d[\d,]*\)?|[—\-–]+|质押|冻结|人民币普通股|普通股|[ABH]股|"
    r"境内上市外资股|境外上市外资股|外资股)$")


def _pic_join(tokens: List[str]) -> str:
    """A printed line's name tokens as one name piece — a space kept only
    where it means one (``5G 通信``, ``HKSCC NOMINES``), dropped between
    CJK characters / full-width punctuation (``中国 A 股`` → ``中国A股``)."""
    text = " ".join(tokens)
    cjk = r"\u4e00-\u9fff\u3000-\u303f\uff00-\uffef（）［］【】"
    return re.sub(rf"(?<=[{cjk}])\s+|\s+(?=[{cjk}])", "", text).strip()


def _pic_name_cut(name: str) -> bool:
    """An assembled picture-text name that still reads cut — a cut form, an
    open bracket, a product tail cut mid-word."""
    return bool(name) and not _name_finished(name)


class _PicHolder:
    """One holder of a picture-text table while its lines are assembled:
    the name lines printed ABOVE its value line, the name text ON it, and
    the lines below it (:meth:`_PictureTextTable._split_between`)."""

    __slots__ = ("head", "own", "nature", "pct", "nums", "tails", "nature_tail")

    def __init__(self, head: List[str], own: str, nature: str, pct: str,
                 nums: List[str]) -> None:
        self.head = head
        self.own = own
        self.nature = nature
        self.pct = pct
        self.nums = nums
        self.tails: List[str] = []
        self.nature_tail = ""

    @property
    def name(self) -> str:
        return "".join(self.head + ([self.own] if self.own else []) + self.tails)

    def row(self) -> str:
        """The holder as a table row: ``|name|nature|ratio|counts|`` (the
        float list prints no ratio and no nature)."""
        cells = [_clean_piece(self.name) or ""]
        nature = _clean_piece(self.nature + self.nature_tail)
        if nature:
            cells.append(nature)
        if self.pct:
            cells.append(self.pct)
        return "|" + "|".join(cells + self.nums) + "|"


class _PictureTextTable:
    """The shareholder tables a quarterly report prints as picture text →
    pipe rows: a synthesized header row and one row per holder, its name
    assembled from the lines the print scattered around its value line. A
    block whose value lines do not carry their own counts (the columns
    interleaved line by line) is left alone — it cannot be read reliably."""

    def __init__(self) -> None:
        self.in_float = False       # the float list's header was met

    def rows(self, line: str) -> List[str]:
        """The pipe rows the picture-text *line* holds — ``[line]`` when it
        is no picture-text shareholder table (a table row, a ``<br>`` block
        naming neither list's header). The block's rows are NOT closed off:
        a table the page cut continues in the rows after the page break."""
        text = line.strip()
        if text.startswith("|") or "<br>" not in text:
            return [line]
        fences = re.findall(r"<!--.*?-->", text)
        text = re.sub(r"<!--.*?-->", "", text)
        for noise in _MD_NOISE:
            if noise != "<br>":
                text = text.replace(noise, "")
        flat = re.sub(r"\s+", "", text.replace("<br>", ""))
        if not (_RE_PIC_HEADER_FULL.search(flat)
                or _RE_PIC_HEADER_FLOAT.search(flat)):
            return [line]
        out: List[str] = fences + [""]
        started = False
        valued = False             # a value line was met (the header is over)
        cur: Optional[_PicHolder] = None
        pre: List[List[str]] = []  # name lines since the last value line
        for piece in (p.strip() for p in text.split("<br>")):
            if not piece:
                continue
            piece = piece.lstrip("#").strip()
            tokens = piece.split()
            flat = "".join(tokens)
            if _RE_PIC_HEADER_FLOAT.search(flat):
                self._close(cur, pre, out)
                cur, pre = None, []
                out.append(_PIC_HEADER_FLOAT_ROW)
                self.in_float = True
                started, valued = True, False
                continue
            if (_RE_PIC_HEADER_FULL.search(flat)
                    or (not started and "股东名称" in flat)):
                self._close(cur, pre, out)
                cur, pre = None, []
                out.append(_PIC_HEADER_FULL_ROW)
                self.in_float = False
                started, valued = True, False
                continue
            if not started:
                continue            # the caption rows above the header
            if (_is_header_level([piece]) or _RE_PIC_HEADING.search(piece)
                    or (not valued and _RE_PIC_LABEL.match(piece))):
                continue            # a header level / the section heading /
                                    # the note headings after the list
            if self.in_float:
                cur, pre, valued = self._float_line(tokens, cur, pre, valued, out)
                continue
            pct = next((k for k, t in enumerate(tokens) if _RE_PIC_PCT.match(t)),
                       None)
            if pct is None:
                pre.append(tokens)
                continue
            nature = (tokens[pct - 1] if pct >= 1
                      and _RE_PIC_NATURE.match(tokens[pct - 1]) else "")
            own = _pic_join(tokens[: pct - (1 if nature else 0)])
            nums = [t for t in tokens[pct + 1:] if _RE_PIC_NUM.match(t)]
            if not any(len(re.sub(r"\D", "", t)) >= 4 for t in nums):
                return [line]      # the count sits on another printed line:
                                   # the block's columns are interleaved
            valued = True
            head = self._close(cur, pre, out)
            cur = _PicHolder([_pic_join(t) for t in head], own, nature,
                             tokens[pct], nums)
            pre = []
        self._close(cur, pre, out)
        return out

    @staticmethod
    def _close(cur: Optional[_PicHolder], pre: List[List[str]],
               out: List[str]) -> List[List[str]]:
        """Close the holder being assembled: the name lines that wait go to
        its tail or stay for the next holder's head (returned), and its row
        is written. With no holder open the waiting lines open the first."""
        if cur is None:
            return pre
        head = _PictureTextTable._split_between(cur, pre)
        out.append(cur.row())
        return head

    @staticmethod
    def _float_line(tokens: List[str], cur: Optional[_PicHolder],
                    pre: List[List[str]], valued: bool, out: List[str]
                    ) -> Tuple[Optional[_PicHolder], List[List[str]], bool]:
        """A printed line of the float list: the holder's name, then its
        count and share class (no ratio, no nature)."""
        first = next((k for k, t in enumerate(tokens)
                      if _RE_PIC_COUNT.match(t)), None)
        if first is None:
            pre.append(tokens)
            return cur, pre, valued
        if cur is not None:
            # the float list prints no nature tail: the waiting lines of a
            # still-cut name are its tail — the rest opens this holder
            while pre and _pic_name_cut(cur.name):
                cur.tails.append(_pic_join(pre.pop(0)))
        head = _PictureTextTable._close(cur, pre, out)
        holder = _PicHolder(
            [h for h in (_pic_join(t) for t in head)],
            _pic_join(tokens[:first]), "", "",
            [t for t in tokens[first:] if _RE_PIC_NUM.match(t)])
        out.append(holder.row())
        return None, [], True

    @staticmethod
    def _split_between(cur: _PicHolder, pre: List[List[str]]
                       ) -> List[List[str]]:
        """The name lines printed between ``cur``'s value line and the next
        one: as far as they continue CUR they become its tails, the rest
        (returned) open the next holder. In order — a cut NATURE takes the
        line that carries its second half; a holder that prints no name text
        at all reads its name below its value line; a name printed AROUND
        the value line has as many lines below as above; a still-cut name
        takes the next line."""
        queue = list(pre)
        nature_cut = bool(cur.nature) and not _RE_PIC_NATURE_WHOLE.fullmatch(cur.nature)
        if (queue and nature_cut and queue[0]
                and _RE_PIC_NATURE.match(queue[0][-1])):
            line = queue.pop(0)
            cur.tails.append(_pic_join(line[:-1]))
            cur.nature_tail = line[-1]
        if not cur.head and not cur.own:
            while queue and (not cur.tails or _pic_name_cut(cur.name)):
                cur.tails.append(_pic_join(queue.pop(0)))
            if queue and queue[0] and all(
                    _RE_PIC_NATURE.match(t) for t in queue[0]):
                cur.nature_tail += "".join(queue.pop(0))
        while queue and len(cur.tails) < len(cur.head):
            cur.tails.append(_pic_join(queue.pop(0)))
        while queue and _pic_name_cut(cur.name):
            cur.tails.append(_pic_join(queue.pop(0)))
        return queue


_PIC_HEADER_FULL_ROW = (
    "|股东名称|股东性质|持股比例|持股数量|持有有限售条件的股份数量|股份状态|数量|")
_PIC_HEADER_FLOAT_ROW = "|股东名称|持有无限售条件股份数量|股份种类|数量|"


class _RowInfo(NamedTuple):
    """One table row classified for the holder grouping."""
    cells: List[str]
    rank: Optional[int]   # the 序号 cell / printed N、 prefix, when carried
    name_idx: int         # the row's name cell — the first name text BEFORE
                          # the row's numbers (-1 = the row names no holder)
    has_values: bool      # a % cell or a count ≥ _VALUE_MIN
    scrap: int            # punctuation-only number cells (`,,` `.`): the
                          # converter dropped them to the row below a wrap
    continuation: bool    # numbers without a name ahead of them: the
                          # holder's other share-class row


def _row_rank(cells: List[str]) -> Tuple[Optional[int], int]:
    """(rank, first index to read): a leading 序号 cell, or a printed
    ``N、`` prefix fused into the name cell (rank only; index stays)."""
    first = next((i for i, c in enumerate(cells) if c), 0)
    if _RE_RANK_CELL.fullmatch(cells[first] or ""):
        return int(cells[first]), first + 1
    if _is_name_text(cells[first]):
        m = _RE_RANK_PREFIX.match(cells[first]) or _RE_RANK_FUSED.match(cells[first])
        if m:
            return int(m.group(1)), first
    return None, first


def _row_info(cells: List[str]) -> _RowInfo:
    rank, start = _row_rank(cells)
    number_idx = [i for i in range(start, len(cells)) if _is_number_cell(cells[i])]
    first_number = number_idx[0] if number_idx else len(cells)
    name_idx = next(
        (i for i in range(start, first_number)
         if _is_name_text(cells[i]) and not _is_nature_cell(cells[i])), -1)
    has_values = any(
        _pct_cell(cells[i]) is not None
        or any(abs(v) >= _VALUE_MIN for v in _cell_numbers(cells[i]))
        for i in number_idx)
    return _RowInfo(
        cells, rank, name_idx, has_values,
        scrap=sum(1 for c in cells if c and _RE_SCRAP.fullmatch(c)),
        continuation=has_values and name_idx < 0)


# a printed name cell ending in the account connector (``中国对外经济贸易
# 信托有限公司－``): the name runs on — the one sign of it, since the
# registry's normalization drops a trailing connector
_RE_OPEN_TAIL = re.compile(r"[－—–\-]\s*$")
# a share-class label the narrow float lists print in the cell after a
# wrapped name tail (``精选混合型证券投资`` | ``人民币普通股``): never part of
# the name
_RE_CLASS_LABEL = re.compile(
    r"^(?:人民币|普通股|境外上市外资股|外资股|境内上市外资股|[ABH]股|优先股)")
# the same label (``人民币普通股``) printed line by line in the 股份种类
# column: a line the converter set on a row of its own is scrap — never the
# wrapped tail of the holder above it (``李燕燕`` + ``人民``)
_CLASS_SCRAP = frozenset(
    ("人民", "人民币", "人民币普", "人民币普通", "人民币普通股", "普", "普通",
     "普通股", "通股", "币普", "币普通股"))


def _join_row_name(cells: List[str], name_idx: int, *,
                   open_tail: bool = True, whole_line: bool = False) -> str:
    """The name ONE row prints across its own cells — the name cell and the
    name text that continues it in the cells after it:
      ``香港中央结算`` | ``有限公司``                      — line by line
      ``香港中央 结算有限`` | ``公司``                      — cut mid-word
      ``西藏藏格创业 公司`` | ``投资集团有限``              — two lines of
        the name cell interleaved (…创业投资集团有限 / 公司)
    A share-class label, a nature word or a number ends the name. A printed
    trailing connector is kept as the OPEN-TAIL marker ``－``
    (:data:`_RE_OPEN_TAIL`) — the name runs on into the next row — unless
    ``open_tail`` is off (a finished holder's name never carries it).
    ``whole_line`` — a numberless row: its cells are the pieces of ONE
    printed line, and a name cell of a single character is a piece of its
    own (``基`` | ``金发起式联接`` — the name column split into two narrow
    cells after a page break; a whole name is never one character)."""
    name, _ = _split_name_nature(cells[name_idx])
    name = _clean_piece(name)
    last = name_idx
    nxt = name_idx + 1
    while (nxt < len(cells) and cells[nxt]
           and _is_name_text(cells[nxt]) and not _is_nature_cell(cells[nxt])):
        piece = cells[nxt].replace(" ", "")
        if piece[0] in "－—–-·([":        # the account / product tail
            name = _clean_piece(name + piece)
        elif len(piece) > 12 or _RE_CLASS_LABEL.match(piece):
            break
        elif (name.endswith("公司") and len(name) > 2
                and not _looks_complete(piece)):
            name = _clean_piece(name[:-2] + piece + "公司")
        elif (_looks_incomplete(name) or (whole_line and len(name) < 2)
              or (not _looks_complete(name) and _looks_complete(piece))):
            name = _clean_piece(name + piece)
        else:
            break
        last = nxt
        nxt += 1
    if open_tail and _RE_OPEN_TAIL.search(cells[last].strip()):
        return name + "－"
    return name


def _row_name(row: _RowInfo) -> Optional[str]:
    """The name a row prints across its own cells, as the registry keys it
    (None when it has none) — a holder whose own row completes its name
    (``香港中央结算有`` | ``限公司``) is whole, whatever the row after it
    looks like; a printed trailing connector is kept as the OPEN-TAIL
    marker ``－``."""
    if row.name_idx < 0:
        return None
    return _join_row_name(row.cells, row.name_idx,
                          whole_line=not row.has_values)


def _aligned_cells(row: _RowInfo) -> List[str]:
    """A row's cells with its 序号 cell dropped; a numberless row also
    drops its leading empties when its text starts the row (the wrapped
    line of a name column that sits after a 序号 column), while a row
    whose first piece is numeric keeps its columns."""
    cells = list(row.cells)
    first = next((i for i, c in enumerate(cells) if c), None)
    if (row.rank is not None and first is not None
            and _RE_RANK_CELL.fullmatch(cells[first] or "")):
        return cells[:first] + cells[first + 1:]
    if (not row.has_values and row.rank is None
            and first is not None and row.name_idx == first):
        return cells[first:]
    return cells


def _fragment(row: _RowInfo, col: int) -> str:
    """A numberless row's text in the name column, cleaned (a printed
    trailing connector kept as the OPEN-TAIL marker ``－``)."""
    text = "".join(row.cells[: col + 1])
    return _clean_piece(text) + ("－" if _RE_OPEN_TAIL.search(text.strip()) else "")


def _parse_cells(cells: List[str], *, fund_table: bool,
                 name_idx: Optional[int] = None
                 ) -> Optional[_Holder]:
    """One (re)assembled holder row → (name, nature, shares, ratio), or
    None when it is not holder data. ``name_idx`` is the name cell when
    the caller knows it (a merged group joins pieces with spaces, which
    the name test would otherwise read past)."""
    cells = _merge_split_numbers(cells)
    if name_idx is None:
        name_idx = next((i for i, c in enumerate(cells) if _is_name_text(c)), -1)
    if name_idx < 0:
        return None
    name, stacked_nature = _split_name_nature(cells[name_idx])
    if not name.strip():
        return None
    # A name cut inside its own row continues in the next cell
    # (:func:`_join_row_name`)
    name = _join_row_name(cells, name_idx, open_tail=False)
    if not name or _RE_AGG_LABEL.match(name):
        return None  # 前10名 aggregate footer — the holder rows are done
    if _RE_ALIAS_ONLY.fullmatch(_RE_FOOTNOTE.sub("", name)):
        return None  # the holder's alias line alone (its share-class row
                     # after a page break): no holder of its own
    # the 序号 column is not a number of the holding
    skip = {0} if name_idx > 0 and _RE_RANK_CELL.fullmatch(cells[0] or "") else set()
    # 股东性质: the first cell AFTER the name matching the nature vocabulary
    # (its line-broken pieces join first — 境内一般 法人).
    nature: Optional[str] = None
    for c in cells[name_idx + 1:]:
        if c and _NATURE_HINT.fullmatch(c.replace(" ", "")):
            nature = _clean_piece(c)
            break
    if nature is None and stacked_nature is not None:
        nature = stacked_nature
    ratio: Optional[float] = None
    pct_cells = [p for p in (_pct_cell(c) for c in cells) if p is not None]
    bare: List[Tuple[int, float]] = []       # bare decimals in (0, 100)
    numerics: List[float] = []
    for i, c in enumerate(cells):
        if i == name_idx or i in skip:
            continue
        values = _cell_numbers(c)
        if not values:
            continue
        numerics.extend(values)
        if (_pct_cell(c) is None and _is_decimal_cell(c)
                and 0 < values[0] < 100):
            bare.append((i, values[0]))
    if pct_cells:
        ratio = _sane_ratio(*pct_cells[-1])   # the last % cell
    elif bare:
        # Bare ratios carry no % sign: the FIRST bare decimal after the
        # name on the stock tables (the ratio column sits before or after
        # the count by template), the LAST one on the fund tables (their
        # ratio column follows the share count).
        ratio = bare[-1][1] if fund_table else bare[0][1]
    # The holding is the row's largest count — never 0: a top-N holder's
    # 0 cells (restricted shares, pledged shares) stand in only when the
    # real count cell failed to read, and a holding of 0 is no position.
    healed = _heal_bare_count(cells, name_idx, skip)
    shares = healed if healed is not None else max(
        (v for v in numerics if v > 0), default=None)
    return name, nature, shares, ratio


# a count the PDF text layer printed without its separators
# (``558,637,997.00`` → ``55863799700``)
_RE_BARE_COUNT = re.compile(r"\d{7,}")


def _heal_bare_count(cells: List[str], name_idx: int,
                     skip: set) -> Optional[float]:
    """The holding of a row that prints its count TWICE — once as the bare
    digit string the PDF text lost the separators of (``55863799700``), once
    with them (``558,637,99`` over ``7.00``; ``9,071,746.`` over ``00`` — the
    narrow float list of the 2024 interim reports). The bare string is that
    count times 10^decimals: read as it stands it is 100 times the holding
    (``55863799700`` stood for 55,863,799,700 shares). Decided only when the
    two forms are the same digits; None when the row prints no such pair."""
    counted = [c for i, c in enumerate(cells)
               if i != name_idx and i not in skip and _cell_numbers(c)]
    for i, cell in enumerate(counted):
        text = cell.strip()
        if not _RE_BARE_COUNT.fullmatch(text):
            continue
        joined = "".join(c for j, c in enumerate(counted) if j != i)
        if re.sub(r"\D", "", joined) != text:
            continue
        decimals = (len(re.sub(r"\D", "", joined.rsplit(".", 1)[1]))
                    if "." in joined else 0)
        return int(text) / (10 ** decimals)
    return None


class _HolderGroup:
    """The rows of ONE printed holder — its value row, the numberless
    rows its name was wrapped onto, a wrapped second line of the same row,
    and its other share-class rows — reassembled cell by cell."""

    __slots__ = ("rows", "n_values", "rank", "name")

    def __init__(self, rows: List[_RowInfo], rank: Optional[int]) -> None:
        self.rows = rows
        self.rank = rank
        self.n_values = sum(1 for r in rows if r.has_values)
        self.name = "".join(_row_name(r) or "" for r in rows)

    def append(self, row: _RowInfo) -> None:
        self.rows.append(row)
        self.n_values += int(row.has_values)
        self.name += _row_name(row) or ""

    def merged_cells(self) -> List[str]:
        """The group's rows joined column by column: layout scrap and a
        share-class row's counts stay out, and a space keeps two pieces
        apart so two counts never fuse."""
        aligned = [_aligned_cells(r) for r in self.rows]
        merged: List[str] = []
        for col in range(max(len(cells) for cells in aligned)):
            parts: List[str] = []
            for row, cells in zip(self.rows, aligned):
                if col >= len(cells) or not cells[col] or _RE_SCRAP.fullmatch(cells[col]):
                    continue
                if row.continuation and _is_number_cell(cells[col]):
                    continue
                parts.append(cells[col])
            merged.append(" ".join(parts))
        return merged

    def class_shares(self) -> Optional[float]:
        """The counts of the holder's extra share-class rows (an A+H
        holder's H-share line under its A-share one), summed."""
        extra = [v for r in self.rows if r.continuation
                 for v in [max(_flatten(r.cells), default=None)] if v is not None]
        return sum(extra) if extra else None


def _flatten(cells: List[str]) -> List[float]:
    values: List[float] = []
    for c in cells:
        values.extend(_cell_numbers(c))
    return values


def _digits(value: float) -> str:
    """A count as its digit string (``33,960,505.00`` → ``33960505``) — two
    counts of one holding compare by prefix, the way a wrap splits them."""
    return str(int(value)) if value == int(value) else f"{value:.2f}".replace(".", "")


def _heads_rank(heads: List[_RowInfo]) -> Optional[int]:
    """The rank a new holder's pending head lines carry — its value row is a
    later line of its name and prints none (``10、广东恒健资产管理有`` over
    ``限公司－广东恒会股权`` + numbers)."""
    return max((r.rank for r in heads if r.rank is not None), default=None)


class _HolderGrouper:
    """Regroups one table's classified rows into printed holders.

    A row carrying a rank opens a holder; so does a value row that names a
    holder — unless it is provably the same holding as the holder before it,
    whose name is still cut (:meth:`_runs_on`: its count repeats / completes
    that holder's, or its name is a plain continuation line opening no holder
    of its own). A value row with no name before its numbers and a wrapped
    second line of the row above it (its number cells are the punctuation the
    converter dropped) belong to the holder before them. A numberless row
    waits until its holder is known — it is the TAIL of the holder before
    it or the HEAD of the one after it (:meth:`_verdict`: print order, a
    printed rank, the registry's known names, then the grammar). A
    column-header row after data and the 前10名 aggregate footer end the
    table."""

    def __init__(self, name_col: Optional[int],
                 known: Optional[_KnownNames] = None) -> None:
        self.col = name_col        # the name column (None until known)
        self.known = known or _KnownNames()   # the registry's known names
        self.groups: List[_HolderGroup] = []
        self.pending: List[_RowInfo] = []
        # per pending row: whether it may close ONLY a visibly cut name (a
        # note row's leading text — it may be the note's own label)
        self.pending_strict: List[bool] = []
        self.current: Optional[_HolderGroup] = None
        self.seen_values = False
        self.ranked = False        # some holder of the table carried a rank

    def add(self, info: _RowInfo, *, strict_tail: bool = False) -> bool:
        """Take one classified row; False when the row ends the table.
        ``strict_tail`` marks a numberless row whose text MIGHT be a wrapped
        name tail (the holder text a note row carries ahead of its heading):
        it is attached only to a name that is visibly cut."""
        info = self._nature_out(info)
        name = _row_name(info)
        joined = _joined(info.cells)
        if self.seen_values and (
                _RE_FUND_PRACTITIONER.match(joined)
                or (not info.has_values and _RE_FUND_SUBHEAD.search(joined))):
            return False        # an ETF report's practitioner table follows
                                # its holder list: the list is over
        if info.name_idx >= 0 and not info.has_values:
            compact = info.cells[info.name_idx].replace(" ", "")
            if _RE_HEADER_LABEL.match(compact):
                if self.seen_values:
                    return False    # a column-header row after data: the next table
                return True         # the header's wrapped second level
            if name and _RE_AGG_LABEL.match(name):
                return False        # 前10名 aggregate footer
        current = self.current
        if (current is not None and info.has_values and info.name_idx >= 0
                and _RE_ALIAS_ONLY.fullmatch(_RE_FOOTNOTE.sub(
                    "", _fold_brackets(info.cells[info.name_idx])
                    .replace(" ", "")))):
            # the holder's alias line (``（简称“中兴新”）注1``) carrying its
            # other share class: more of the holder before it, naming none
            self._flush_tails()
            current.append(info._replace(
                cells=self._cells_with(info, ""), name_idx=-1,
                continuation=True))
            return True
        if not info.has_values:
            # a numberless row: the head / tail of a wrapped name
            if info.name_idx < 0:
                return True         # labels / empties only
            if not self.seen_values and not self._opens_first(info):
                return True
            self.pending.append(info)
            self.pending_strict.append(strict_tail)
            return True
        self.seen_values = True
        if self.col is None and info.name_idx >= 0:
            self.col = info.name_idx
        if info.continuation and self._open_from_pending(info, current):
            return True
        stacked = (self._split_stacked_name(info, current)
                   if current is not None else None)
        if stacked is None and current is not None and name:
            # the row's name cell opens with the line that CLOSES the cut
            # name of the holder before it and runs on into the row's own
            # holder — the first row after a page break stacks the previous
            # holder's wrapped tail on top of the next one's whole name
            # (``蓝筹精选混合型证券投资基金`` + ``招商银行股份有限公司－兴全合润…``
            # over the NEXT holder's numbers)
            whole = current.name
            if self.pending and not self._pending_new_rank(current):
                # the holder's wrapped lines that wait are the rest of its
                # cut name: this row's first piece closes it only together
                # with them (``…指数投资基`` waiting over ``金 中国铁建…``)
                whole += "".join(
                    _fragment(r, self.col or 0) for r in self.pending)
            stacked = _split_runon(name, whole, self.known)
            if stacked is not None and whole is not current.name:
                self._flush_tails()
        tail_row: Optional[_RowInfo] = None
        if stacked is not None:
            # the row's name cell opens with the TAIL of the holder
            # before it: the tail closes that holder, the rest is the
            # row's own holder (its numbers stay its own)
            tail, head = stacked
            tail_row = info._replace(
                cells=self._cells_with(info, tail), has_values=False,
                continuation=False, rank=None)
            current.append(tail_row)
            info = info._replace(
                cells=self._with_name(info, head, alone=True))
            name = head
        if current is not None and stacked is None and (
                info.continuation or current.n_values == 0
                or info.scrap >= 2
                or (self.ranked and info.rank is None
                    and not self._pending_new_rank(current)
                    and (name is None or self._runs_on(current, info, name)))):
            # more of the holder before it: its share-class row, its
            # numbers, or the wrapped second line of its own row — and, in
            # a table that prints ranks, an unranked value row that is
            # provably the same holding (never the row a ranked line opened)
            self._flush_tails()
            current.append(info)
            return True
        if info.name_idx < 0:
            return True             # numbers with no holder to belong to
        heads: List[_RowInfo] = []
        self._place(name, heads)
        if tail_row is not None and current is not None:
            # print order: the wrapped lines that waited come before the
            # tail this row carried — the name reads in the printed order
            current.rows.remove(tail_row)
            current.rows.append(tail_row)
            current.name = "".join(_row_name(r) or "" for r in current.rows)
        if (not heads and current is not None and info.rank is None
                and self._runs_on(current, info, name)):
            # the value row's own name is the next line of the holder
            # before it — its cut form / product tail wrapped onto the
            # line that carries the numbers (``香港中央结算有限公`` over
            # ``司``, ``…－银华中小盘`` over ``精选混合型证券投资``): more of
            # that holder, its numbers the holder's
            current.append(info)
            return True
        rank = info.rank if info.rank is not None else _heads_rank(heads)
        self.current = _HolderGroup(heads + [info], rank)
        self.ranked = self.ranked or rank is not None
        self.groups.append(self.current)
        return True

    def _runs_on(self, current: Optional[_HolderGroup], info: _RowInfo,
                 name: Optional[str]) -> bool:
        """A value row that carries numbers of its own continues the holder
        before it ONLY on evidence that it is the same holding: its count
        repeats or completes the holder's (a number the wrap split over the
        row's lines, the holder's pledge / freeze line), or its name line is
        the next line of the holder's CUT name and opens no holder of its
        own. A row with a name of its own and another count is another
        holder (``中国建设银行股份有限公`` after ``中国银行股份有限公司－``: a cut
        name used to take the next value row unconditionally, and a dozen
        lists lost the next holder's position on 2026-12-06). The grammar
        alone cannot tell a cut LATIN name — the registry can: a Latin name
        the registry knows in a longer form is cut (:meth:`_cut_latin`)."""
        if current is None or not info.has_values:
            return False
        if self._completes_known(current, name):
            return True
        if (_name_finished(current.name) and not self._cut_latin(current.name)):
            return False
        if self._same_holding(current, info, name):
            return True
        if not name or not _continuation_piece(name, self.known):
            return False
        return not (self.known.opens(name) and _may_open(name))

    def _completes_known(self, current: _HolderGroup,
                         name: Optional[str]) -> bool:
        """The row's name completes the current holder's CUT name into a
        holder the registry knows whole (``西藏藏格创`` + ``业投资集团有限
        公司``, each line printed with numbers of its own): one holding. A
        current name that reads whole is never completed this way — the
        bank's own row and its custodian fund's row concatenate to a known
        name too."""
        if (not name or self.known.is_whole(current.name)
                or _looks_complete(current.name)):
            return False
        return self.known.is_whole((current.name + name).replace(" ", ""))

    def _cut_latin(self, name: str) -> bool:
        """A Latin-only name that is the printed prefix of a known holder's
        name (``HKSCC NOMINEES`` of ``HKSCC NOMINEES LIMITED`` — a page break
        printed the rest, with the whole count, on the row below): cut,
        though the CJK grammar cannot tell."""
        return (bool(_RE_LATIN_ONLY.fullmatch(name))
                and self.known.is_cut_prefix(name.strip()))

    @staticmethod
    def _counts(row: _RowInfo) -> List[str]:
        """The row's holdings as digit strings — its counts of a thousand
        units at least (never a ratio)."""
        return [_digits(v) for c in row.cells for v in _cell_numbers(c)
                if v >= _COUNT_MIN]

    def _opens_own(self, name: Optional[str]) -> bool:
        """A value row's name that reads as a WHOLE holder of its own: the
        registry vouches for it, or it is a closed legal entity and no bare
        continuation (``业有限公司`` / ``司``). Such a row is never the
        tail line of the holder before it — not even when both carry the
        very same count: seven holders of one list may hold 175,763,182
        shares each (2026-12-06, 000617 2020Q1)."""
        if not name or _RE_BARE_SUFFIX.match(name) or _RE_SUFFIX_LED.match(name):
            return False
        return bool(
            (self.known.opens(name) and _may_open(name))
            or (_looks_complete(name) and _RE_STRONG_END.search(name)))

    def _same_holding(self, current: _HolderGroup, info: _RowInfo,
                      name: Optional[str]) -> bool:
        """The row repeats or completes the holder's own count (``33,960,505``
        over ``33,960,505.00``; ``558,637`` over ``558,637,997`` — the wrap
        cut the number): one count's digits start with the other's."""
        if self._opens_own(name):
            return False
        mine = [d for r in current.rows if r.has_values
                for d in self._counts(r)]
        theirs = self._counts(info)
        return bool(mine and theirs) and any(
            a == b or a.startswith(b) or b.startswith(a)
            for a in mine for b in theirs)

    def _pending_new_rank(self, current: Optional[_HolderGroup]) -> bool:
        """A pending numberless row carries a rank above the current
        holder's: the NEXT holder's first line, printed with its rank — the
        value row after it belongs to that holder, not to the one before
        (``10、广东恒健资产管理有`` over ``限公司－广东恒会股权`` + numbers)."""
        return any(
            r.rank is not None and (
                current is None or current.rank is None
                or r.rank > current.rank)
            for r in self.pending)

    @staticmethod
    def _nature_out(info: _RowInfo) -> _RowInfo:
        """A row whose holder NATURE is stacked under its name inside the
        name cell (``易信托有限公司－外贸信托－高 基金、理财产品等`` — the
        narrow layout a page break leaves): the nature moves to the row's
        first empty cell after the name, so a wrapped tail joins the name
        without the nature word in between (``…－高毅晓峰鸿远集合资金信托
        计划``, nature read as before)."""
        if info.name_idx < 0:
            return info
        name, nature = _split_name_nature(info.cells[info.name_idx])
        if nature is None or not name:
            return info
        cells = list(info.cells)
        cells[info.name_idx] = name
        slot = next((i for i in range(info.name_idx + 1, len(cells))
                     if not cells[i]), None)
        if slot is None:
            cells.append(nature)
        else:
            cells[slot] = nature
        return info._replace(cells=cells)

    def _open_from_pending(self, info: _RowInfo,
                           current: Optional[_HolderGroup]) -> bool:
        """The value row carries numbers but no name (a ``continuation``
        row) while numberless rows wait and the holder before is FINISHED
        and has its own numbers: in the line-per-row conversion those rows
        are the head of the holder this row belongs to — its name was
        printed on the lines above its numbers (``中国工商银行`` /
        ``股份有限公司`` / ``－华夏沪深300`` over a row of numbers alone). The
        first line must open a holder of its own (the registry vouches for
        it, or it carries a corporate form with no generic product word).
        Opens the holder — this row is its value row — and returns True;
        False leaves the row to the rules that follow."""
        if (current is None or current.n_values == 0 or not self.pending
                or not _name_finished(current.name)):
            return False
        first = next(
            (_fragment(r, self.col or 0) for r in self.pending
             if _fragment(r, self.col or 0)), "")
        if (not first or not _may_open(first)
                or _RE_KNOWN_TAIL.match(first)
                or not (self.known.opens(first) or _rule_head(first))):
            return False
        heads = list(self.pending)
        self.pending.clear()
        self.pending_strict.clear()
        self.current = _HolderGroup(
            heads + [info._replace(continuation=False)],
            info.rank if info.rank is not None else _heads_rank(heads))
        self.groups.append(self.current)
        return True

    def _opens_first(self, info: _RowInfo) -> bool:
        """Before the first holder, a numberless row counts only when its
        text sits in the name column (a wrapped first head)."""
        if self.col is not None:
            return any(info.cells[: self.col + 1])
        return info.name_idx == next((i for i, c in enumerate(info.cells) if c), -1)

    def _flush_tails(self) -> None:
        """The pending numberless rows are tails of the holder before
        them (the rule the end of a table applies)."""
        self._place(None, [])

    def _place(self, next_name: Optional[str], heads: List[_RowInfo]) -> None:
        """Attach the pending numberless rows, in print order, to the holder
        before them (TAIL) or to the one starting at `next_name` (HEAD) —
        :meth:`_verdict` decides each line. Once a line opened the next
        holder, the lines that continue THAT head follow it
        (:meth:`_continues_head`)."""
        current = self.current
        queue: List[Tuple[_RowInfo, bool]] = list(
            zip(self.pending, self.pending_strict))
        self.pending.clear()
        self.pending_strict.clear()
        if next_name is not None:
            # the value row's name without the nature stacked under it
            next_name = _split_name_nature(next_name)[0].strip() or None
        head_text = ""
        pos = 0
        while pos < len(queue):
            row, strict = queue[pos]
            pos += 1
            frag = _fragment(row, self.col or 0)
            if current is None:
                heads.append(row)
                head_text += frag
                continue
            if (row.rank is not None and (
                    current.rank is None or row.rank > current.rank)):
                # a printed rank above the current holder's: the line opens
                # the next holder whatever it reads — and the value row
                # after it is that holder's (``10、广东恒健资产管理有`` over
                # ``限公司－广东恒会股权`` + numbers)
                heads.append(row)
                head_text += frag
                continue
            split = (_split_closing(frag, current.name)
                     if next_name is not None else None)
            if split is None and next_name is not None:
                # the cut product tail's counterpart of the bracket split
                nxt = queue[pos][0] if pos < len(queue) else None
                split = _split_runon(
                    frag, current.name, self.known,
                    _fragment(nxt, self.col or 0) if nxt is not None else "",
                    next_name)
            if split is not None:
                # one row prints the tail that CLOSES the current name's
                # open bracket / cut product tail and the head of the next
                # holder (``伙）`` + ``中国工商``): each goes its own way
                tail, head = split
                current.append(row._replace(cells=self._cells_with(row, tail)))
                queue.insert(pos, (row._replace(
                    cells=self._cells_with(row, head)), strict))
                continue
            if strict and not (_looks_incomplete(current.name)
                              or _product_cut(current.name)):
                continue    # a note row's leading text (``战略投资者或一般
                            # 法人成为``) is no tail of a whole name
            if head_text and self._continues_head(head_text, current.name, frag):
                heads.append(row)
                head_text += frag
                continue
            verdict = self._verdict(current.name, frag, next_name,
                                    pos >= len(queue))
            if verdict == "tail":
                # the group's name gains the row's own name text once (the
                # old code added it twice for a row whose text sits in the
                # name column, and judged the lines after on the doubled name)
                before = current.name
                current.append(row)
                current.name = before + (current.name[len(before):] or frag)
            elif verdict == "head":
                heads.append(row)
                head_text += frag

    @staticmethod
    def _continues_head(head_text: str, current_name: str, frag: str) -> bool:
        """A line that continues the head of the NEXT holder, already opened
        by an earlier pending line: that head is still cut, or — the holder
        before it being whole — the line is a continuation piece (connector-
        led, a corporate suffix, a generic product word)."""
        if not _name_finished(head_text):
            return True
        return _name_finished(current_name) and bool(
            _RE_TAIL_LED.match(frag) or _RE_SUFFIX_TAIL.match(frag)
            or _RE_BARE_SUFFIX.match(frag) or _RE_GENERIC_HEAD.match(frag))

    def _verdict(self, name: str, frag: str, next_name: Optional[str],
                 last: bool) -> str:
        """Where a numberless row's text (``frag``) belongs — ``tail`` of the
        holder named ``name`` before it, ``head`` of the holder whose value
        row names ``next_name`` (None = the table ends here), or ``drop``;
        ``last`` = no further numberless row waits before that value row.
        The order of evidence is the one the placement notes give: print
        order, the registry, then the grammar."""
        if next_name is None:
            # the table ends here: a tail on clear evidence only
            return ("tail" if frag and (
                _looks_incomplete(name) or _product_cut(name)
                or len(frag) <= _TAIL_MAX) else "drop")
        if not frag:
            return "tail"
        if name.endswith("－"):
            return "tail"        # the printed name ends in the account
                                # connector: the line after it is its tail
        known_head = self.known.opens(frag) and _may_open(frag)
        if _looks_incomplete(name):
            # a cut form / an open bracket continues — unless the line is
            # the vouched start of another holder (the cut then heals)
            return "head" if known_head else "tail"
        if _RE_PERSON.fullmatch(name) and _RE_PERSON.fullmatch(frag):
            return "drop"        # two personal names: a holder of its own
                                # whose numbers the converter lost
        if _RE_LATIN_ONLY.fullmatch(frag) and _RE_CJK_TAIL.search(name):
            return "head"        # Latin words never continue a Chinese
                                # name — they open the next holder
        if (_RE_TAIL_LED.match(frag) or _RE_SUFFIX_TAIL.match(frag)
                or _RE_BARE_SUFFIX.match(frag)):
            return "tail"        # the account / product tail of the name,
                                # or the corporate form it was cut inside
        if _product_cut(name):
            # print order: the piece wraps the cut product tail, unless it
            # opens a holder of its own — vouched by the registry, or a
            # corporate form right before a value row that lacks its head
            if known_head:
                return "head"
            if last and _rule_head(frag) and _needs_head(next_name):
                return "head"
            return "tail"
        if _needs_head(next_name):
            return "head"        # the next holder's name cannot stand
                                # alone: the line opens it
        next_whole = _looks_complete(next_name)
        whole_known = self.known.is_whole(frag)
        if _RE_PERSON.fullmatch(name):
            # a personal name is whole: the line after it opens the next
            # holder — unless it is a whole legal entity before a value
            # row that stands alone: the concert party a report prints
            # under the holder's own name (``李东生`` over ``宁波九天联成…``)
            if whole_known or _RE_FORM_TAIL.search(frag):
                return "head" if not next_whole else "tail"
            return "head" if (known_head or not next_whole
                              or _looks_complete(frag + next_name)) else "tail"
        if known_head:
            # the start of a known holder opens one — whatever the whole
            # name before it looks like (the tie of two readable joins used
            # to go to the tail: the next holder's first line fused onto a
            # finished fund product, 2026-12-06)
            return "head"
        if _RE_KNOWN_TAIL.match(frag):
            return "tail"        # a designation that follows a whole name
                                # (``回购专用证券账户``)
        if _RE_STRONG_END.search(name) and not _bracket_runon(name):
            # a whole legal entity: nothing runs on after it
            if name.endswith(")"):
                # a bracket may close a product tail (``(LOF)``): only an
                # institution-led line opens a holder after it — the run-on
                # into a partnership (``－国投(上海)`` + ``科技成果…(有限
                # 合伙)``) stays a tail
                return "head" if _RE_INSTITUTION_HEAD.match(frag) else "tail"
            return "head"
        # the grammar's own evidence: the join that reads as a complete name
        tail_ok = _looks_complete(name + frag)
        head_ok = _looks_complete(frag + next_name)
        if head_ok and not tail_ok:
            return "head"
        if tail_ok:
            # both joins read whole: a corporate-form line before a value
            # row that lacks its head opens the holder
            return "head" if (head_ok and _rule_head(frag)
                              and not next_whole) else "tail"
        return "head" if (len(frag) > 4 or not next_whole) else "tail"


    @staticmethod
    def _split_stacked_name(info: _RowInfo, current: _HolderGroup
                            ) -> Optional[Tuple[str, str]]:
        """(tail, head) when a value row's name cell opens with the TAIL
        that closes the unfinished name of the holder before it and runs
        on into the row's own holder — two wrapped column lines the
        conversion printed in one cell (``伙）`` over ``中国工商银行股份
        有限公司－…``). The holder before must be visibly unfinished (an
        unclosed bracket, a dangling separator, a cut form) and the tail
        must close a legal entity; a whole holder before, or a tail that
        merely ends in a word like 银行 / 基金 / 信托, means the cell is one
        name (``陕西省国际信托股份有限公司－…``). None then."""
        if info.name_idx < 0 or not info.has_values:
            return None
        text = info.cells[info.name_idx].strip()
        if not text or not _RE_CJK_HEAD.match(text):
            return None            # Latin-led cells: no entity grammar
        if not _looks_incomplete(current.name):
            return None            # the holder before is whole on its own
        cut = _next_entity_end(text, 0, closed_only=True)
        if cut is None or cut >= len(text):
            return None
        tail, head = text[:cut].strip(), text[cut:].strip()
        if (len(head) < 4 or not _RE_CJK_HEAD.match(head)
                or _RE_SUFFIX_LED.match(head)
                or not _looks_complete(current.name + tail)):
            return None
        return tail, head

    @staticmethod
    def _cells_with(row: _RowInfo, text: str) -> List[str]:
        """The row's cells with only ``text`` left, in its name column."""
        cells = [""] * len(row.cells)
        col = row.name_idx if row.name_idx >= 0 else 0
        if col < len(cells):
            cells[col] = text
        return cells

    @staticmethod
    def _with_name(row: _RowInfo, text: str, *,
                   alone: bool = False) -> List[str]:
        """The row's cells with ``text`` in place of its name cell — and,
        with ``alone``, the name text that continued it in the cells after
        it cleared (``text`` is the whole remaining name then)."""
        cells = list(row.cells)
        if 0 <= row.name_idx < len(cells):
            cells[row.name_idx] = text
            if alone:
                for i in range(row.name_idx + 1, len(cells)):
                    if (cells[i] and _is_name_text(cells[i])
                            and not _is_nature_cell(cells[i])):
                        cells[i] = ""
        return cells

    def finish(self) -> List[_HolderGroup]:
        self._place(None, [])
        return [g for g in self.groups if g.n_values > 0 or g.rank is not None]


def _split_closing(frag: str, name: str) -> Optional[Tuple[str, str]]:
    """(tail, head) when a numberless row's text both CLOSES the open
    bracket of the name before it and opens the next holder's name — two
    wrapped lines the converter printed as one row (``伙）`` + ``中国工商``);
    None when the text is one or the other."""
    if name.count("(") <= name.count(")") or ")" not in frag:
        return None
    cut = frag.index(")") + 1
    head = frag[cut:].strip("、.． ")
    return (frag[:cut], head) if len(head) >= 2 else None


# a count a page-break layout fused AHEAD of the prose of a note in the
# same cell (``29,894,1001月3日，公司新股成为前十名…`` — no space left): the
# cell is no pure number cell, but the grouped count that opens it is the
# holding. What follows at once is prose: a CJK character within four
# characters, never three more digits (another count) nor a 万股 unit
_RE_LEADING_COUNT = re.compile(
    r"^(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?)(?=\s*(?!\d{3})(?![\s\S]{0,3}万[股份])"
    r"(?=[\s\S]{0,4}[\u4e00-\u9fff]))")


def _leading_count(cell: str) -> Optional[float]:
    """The grouped count a cell prints ahead of prose fused into it, else
    None (a pure number cell is read by :func:`_cell_numbers`; a count
    followed by more numbers alone, by a 万股 unit, is none of this)."""
    m = _RE_LEADING_COUNT.match(cell.strip())
    return float(m.group(1).replace(",", "")) if m else None


def _parse_holder_row(group: _HolderGroup, *, fund_table: bool) -> Optional[_Holder]:
    """One (re)assembled holder → (name, nature, shares, ratio), or None
    when it is not holder data. An A+H holder's share-class rows add
    their counts to the holding. The holding is also read off each row's
    OWN cells: a page break prints the running footer into the row a Latin
    name's first line sits on, and the footer's pieces bury the count the
    column-wise join (``比亚迪股 1,097,459,799``) — the largest count any
    row prints on its own is the holding."""
    parsed = _parse_cells(group.merged_cells(), fund_table=fund_table)
    if parsed is None:
        return None
    own = max(
        [v for r in group.rows if not r.continuation
         for c in r.cells if not _RE_BARE_COUNT.fullmatch(c.strip())
         for v in _cell_numbers(c)]
        + [v for r in group.rows if not r.continuation
           for v in (_leading_count(c) for c in r.cells) if v is not None
           and v >= _COUNT_MIN],
        default=None)
    if own is not None and own >= _COUNT_MIN and (
            parsed[2] is None or own > parsed[2]):
        parsed = (parsed[0], parsed[1], own, parsed[3])
    extra = group.class_shares()
    if extra is not None and parsed[2] is not None:
        parsed = (parsed[0], parsed[1], parsed[2] + extra, parsed[3])
    return parsed


def _overflow_row(prev: _Holder, row: _Holder) -> bool:
    """A holder printed AFTER the tenth row of a top-10 list is one of the
    list's own when the row reads as the list's next line: a holding no
    larger than the row before it (the lists are ordered by holding — a
    tie group at the tenth place is why an issuer prints more than ten),
    a ratio no larger too, and a name that is a holder's and no note row
    (``上述股东关联关系…的说明``, ``合计``, a chopped nature word)."""
    name, _nature, shares, ratio = row
    if not name or len(name) < 2 or _RE_OVERFLOW_NOTE.search(name):
        return False
    if not (_RE_PERSON.search(name) or _RE_OVERFLOW_LATIN.search(name)):
        return False
    if _is_nature_cell(name) or _NATURE_HINT.fullmatch(name.replace(" ", "")):
        return False
    if (shares is None or prev[2] is None
            or shares < _COUNT_MIN or shares > prev[2] * (1 + 1e-9)):
        return False
    return ratio is None or (
        prev[3] is not None and ratio <= prev[3] + 1e-6)


def _admit_overflow(kept: List[_Holder], rest: List[_Holder]) -> List[_Holder]:
    """The list's ten rows plus the holders printed after them — each
    while it reads as the list's next line, at most _LIST_OVERFLOW_MAX."""
    out = list(kept)
    for row in rest[:_LIST_OVERFLOW_MAX]:
        if not out or not _overflow_row(out[-1], row):
            break
        out.append(row)
    return out


def _merge_print_order(parts: List[List[_Holder]]) -> List[_Holder]:
    """The half tables of one list joined in print order, a holder counted
    once (by name)."""
    merged: List[_Holder] = []
    names: set[str] = set()
    for holders in parts:
        for holder in holders:
            if holder[0] not in names:
                names.add(holder[0])
                merged.append(holder)
    return merged


def _printed_digits(value: float) -> str:
    """A count as the digits its text carries (``0.45706835`` — a count
    whose separators the layout turned into a decimal point — is
    ``45706835``)."""
    if value == int(value):
        return str(int(value))
    return f"{value:.10f}".rstrip("0").replace(".", "").lstrip("0")


def _share_capital(implied: List[float]) -> Optional[float]:
    """The share capital a list's rows agree on: the value most of them
    imply within three percent (wrong counts scatter; the right ones
    cluster), None under three agreeing rows."""
    best: Optional[float] = None
    votes = 0
    for value in implied:
        near = sum(1 for other in implied if 0.97 <= other / value <= 1.03)
        if near > votes:
            best, votes = value, near
    return best if votes >= 3 else None


# the characters the two lists' spellings of one holder may differ by for
# the rows to be the same holder's (a stray ``基金、`` the interleaved print
# left after the name — never an account tail: ``中国银行股份有限公司`` and
# its ``－华泰柏瑞…`` fund are different holders)
_DEBRIS_MAX = 4


def _sibling_row(by_name: Dict[str, _Holder], name: str) -> Optional[_Holder]:
    """The other list's row for the same holder: the row of that name, else
    — when exactly one exists — a row whose name is this name plus or minus
    a few debris characters (``全国社保基金一一八组合`` in the float list,
    ``…组合基金`` in the full one)."""
    hit = by_name.get(name)
    if hit is not None:
        return hit
    close = [h for other, h in by_name.items()
             if min(len(other), len(name)) >= 6
             and abs(len(other) - len(name)) <= _DEBRIS_MAX
             and (other.startswith(name) or name.startswith(other))]
    return close[0] if len(close) == 1 else None


def _ratio_scale(shares: float, ratio: float, total: float) -> Optional[float]:
    """The power of ten a ratio printed WITHOUT its decimal point is off
    by, when the count is the right one: the count fits the share capital
    once the ratio is divided by 100 or 1000 (``96.0`` for ``0.96`` — the
    layout dropped the point after the leading zero). None when no scale
    fits."""
    for scale in (100.0, 1000.0):
        if 0.9 <= shares / (ratio / scale) * 100 / total <= 1.1:
            return scale
    return None


def _heal_cut_counts(full: List[_Holder], float_: List[_Holder]) -> None:
    """The two lists of one stock report side by side: each row's count
    must imply the share capital the list's other rows imply (the ratio is
    the row's own witness), and the other list's row for the same holder
    is the evidence that heals a count the layout cut (``589`` of
    ``1,071,575,589`` — a page break dropped the leading groups;
    ``67,500,000`` for a 3.99% holding). A count its ratio convicts and no
    evidence heals is no holding count (None) — never a number known to be
    wrong — unless the count is the right one and the RATIO lost its
    decimal point (a ratio printed with no decimals that fits the capital
    once scaled: the ratio is repaired, the count kept). A float list
    prints no ratio: its rows are healed on a cut's digit relation alone —
    looked for where the row sits out of the lists' descending print order
    — never voided (the order alone convicts nothing: a merged list may be
    misordered). A size heals only when it implies the same share capital
    within ten percent — an A+H issuer's float list counts A shares alone,
    and a holder with many H shares fails that test. A full-list row whose
    count did not read (the layout broke its count cell) takes the other
    list's count for the same holder when the row's own ratio vouches for
    that size. The lists are edited in place."""
    for rows, other in ((full, float_), (float_, full)):
        by_name = {h[0]: h for h in other}
        total = _share_capital([h[2] / h[3] * 100 for h in rows
                                if h[2] and h[3] and h[3] >= 0.2])
        for i, row in enumerate(rows):
            name, nature, shares, ratio = row
            after = rows[i + 1][2] if i + 1 < len(rows) else None
            if shares is None:
                # no count read (the layout broke the count cell): the other
                # list's row for the same holder IS the count when the row's
                # own ratio vouches for that size — a float list's count of
                # A shares alone, or a cut one, fails that test
                sibling = _sibling_row(by_name, name)
                cand = sibling[2] if sibling else None
                if (cand is not None and total and ratio and ratio >= 0.2
                        and 0.9 <= cand / ratio * 100 / total <= 1.1):
                    rows[i] = (name, nature, cand, ratio)
                continue
            scaled = bool(total and ratio and ratio >= 0.2)
            if scaled:
                convicted = not 0.7 <= shares / ratio * 100 / total <= 1.3
            else:
                # no ratio to witness with (a float list, a list whose rows
                # agree on no share capital): a count smaller than the next
                # row's is out of the lists' descending print order
                convicted = after is not None and shares < after
            if not convicted:
                continue
            sibling = _sibling_row(by_name, name)
            cand = sibling[2] if sibling else None
            if cand is not None and cand != shares:
                mine, theirs = _printed_digits(shares), _printed_digits(cand)
                digits_vouch = cand > shares and len(mine) >= 3 and (
                    theirs.endswith(mine) or mine == theirs)
                ratio_vouch = bool(
                    scaled and 0.9 <= cand / ratio * 100 / total <= 1.1)
                if digits_vouch or ratio_vouch:
                    rows[i] = (name, nature, cand, ratio)
                    continue
            if scaled:
                # a ratio that printed with decimals is intact: a misfit is
                # the count's (a count cut at its end scales like a ratio
                # that lost its point — only the decimals tell them apart)
                scale = (_ratio_scale(shares, ratio, total)
                         if ratio == int(ratio) else None)
                if scale is None:
                    rows[i] = (name, nature, None, ratio)
                else:
                    rows[i] = (name, nature, shares, round(ratio / scale, 4))


# a count whose comma groups the layout displaced (``1,38,831,524``): read by
# its digits alone
_RE_LOOSE_COUNT = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{1,3}){2,}(?![\d,])")


def _row_counts(group: _HolderGroup) -> set[float]:
    """Every count-sized number the holder's own rows print: number cells,
    a count fused ahead of prose, and — in a cell that is no pure number
    cell — every comma-grouped number it carries (``64,377,363 27,013,367 0
    52,638,405 -235,165 0``: a minus sign keeps the whole cell from
    reading; ``1,38,831,524``: the layout displaced the separators)."""
    values: set[float] = set()
    for row in group.rows:
        if row.continuation:
            continue
        for cell in row.cells:
            numbers = _cell_numbers(cell)
            values.update(v for v in numbers if v >= _COUNT_MIN)
            if not numbers:
                values.update(float(m.group(0).replace(",", ""))
                              for m in _RE_LOOSE_COUNT.finditer(cell))
            lead = _leading_count(cell)
            if lead is not None and lead >= _COUNT_MIN:
                values.add(lead)
    return values


def _repick_row_counts(holders: List[_Holder],
                       groups: List[_HolderGroup]) -> None:
    """Each holder row's count re-read against its own table: the share
    capital the table's rows agree on (each ratio its row's witness) says
    what a holding must be, and a count that does not imply it — None, or
    convicted as in :func:`_heal_cut_counts` — yields to exactly ONE
    count-sized number among the row's own cells that does (``99,999,926``
    was picked for the ``62,523,366`` the holding column prints: the
    parenthesized change column is the row's larger number; ``705,35``
    glued onto ``83,705,357``). Two different numbers fitting, or none,
    change nothing. The list is edited in place."""
    total = _share_capital([h[2] / h[3] * 100 for h in holders
                            if h[2] and h[3] and h[3] >= 0.2])
    if not total:
        return
    for i, (holder, group) in enumerate(zip(holders, groups)):
        name, nature, shares, ratio = holder
        if not ratio or ratio < 0.2:
            continue
        wanted = ratio * total / 100
        if shares is not None and 0.7 <= shares / wanted <= 1.3:
            continue
        fits = sorted(v for v in _row_counts(group)
                      if 0.94 <= v / wanted <= 1.06)
        if len(fits) == 1 and fits[0] != shares:
            holders[i] = (name, nature, fits[0], ratio)


class HolderExtractor:
    """Markdown → HolderRow extraction (keyword pass).

    ``known_names`` — the holder names the registry already holds (the
    build passes the names at least two reports print, see
    ``sql_views/builds/financial_report/upsert/holder_known_names.sql``):
    the evidence that a wrapped name line opens a holder of its own
    (:class:`_KnownNames`). None / empty on a first build — the grammar
    alone then decides."""

    def __init__(self, known_names: Optional[Iterable[str]] = None) -> None:
        self._known = _KnownNames(known_names or ())

    def parse_stock_md(self, code: str, report_date: date,
                       md: str) -> List[HolderRow]:
        """Extract the stock report's holder tables (full + float lists)."""
        raw: List[str] = []
        picture = _PictureTextTable()
        for ln in md.splitlines():
            for piece in _unpack_packed_row(ln):
                raw.extend(picture.rows(piece))
        lines = [clean_md_table_line(ln) for ln in raw]
        tables = self._scan_stock_tables(lines)
        full = self._pick_list(tables, _KIND_FULL)
        float_ = self._pick_list(tables, _KIND_FLOAT)
        _heal_cut_counts(full, float_)
        rows: List[HolderRow] = []
        for list_type, holders in ((_KIND_FULL, full), (_KIND_FLOAT, float_)):
            rows.extend(
                HolderRow(code=code, sec_type=SEC_TYPE_STOCK,
                          report_date=report_date, list_type=list_type,
                          rank=rank_pos, holder_name=name,
                          holder_nature=nature, hold_shares=shares,
                          hold_ratio_pct=ratio)
                for rank_pos, (name, nature, shares, ratio)
                in enumerate(holders, start=1))
        return rows

    def parse_fund_md(self, code: str, report_date: date,
                      md: str) -> List[HolderRow]:
        """Extract the fund report's top-10 holder table (fund_holder).

        A report prints the list twice in places (its summary and its body):
        a table whose every holder was already read is that repeat and is
        skipped. Inside ONE table a name may print twice and both rows
        stand (``中国人寿保险股份有限公司`` as #1 and as #9 — the report-wide
        name de-duplication used to drop the second position). The row the
        report prints outside the ten (``-`` / ``11`` in the 序号 column: the
        ETF's own feeder fund) is a holder too and follows them."""
        raw_lines = md.splitlines()
        lines = [clean_md_table_line(ln) for ln in raw_lines]
        marker_lines = [clean_md_line_no_pipes(ln) for ln in raw_lines]
        holders: List[_Holder] = []
        seen: set[str] = set()
        for idx, marker in enumerate(marker_lines):
            if not _HEADING_FUND.search(marker):
                continue
            header_idx = self._header_after(lines, idx)
            if header_idx is None:
                continue
            _, found, _ = self._parse_table_at(lines, header_idx)
            if not found or all(holder[0] in seen for holder in found):
                continue        # nothing, or the same list printed again
            seen.update(holder[0] for holder in found)
            holders.extend(found)
            if len(holders) >= _COMPLETE_LIST_MIN:
                break
        return [
            HolderRow(code=code, sec_type=SEC_TYPE_ETF, report_date=report_date,
                      list_type=_KIND_FUND, rank=rank_pos, holder_name=name,
                      holder_nature=nature, hold_shares=shares,
                      hold_ratio_pct=ratio)
            for rank_pos, (name, nature, shares, ratio)
            in enumerate(holders, start=1)]

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    def _scan_stock_tables(self, lines: List[str]) -> List[Tuple[int, List[_Holder]]]:
        """Every top-10 holder table of the report in print order, with
        the list it belongs to (``_KIND_*``; other holder-shaped tables
        are dropped). A table starts at a header row naming the NAME
        column — spelled whole, interleaved across the row's cells, on the
        bottom lines of a note block fused into it, or across two rows —
        or, when the converter lost that row, at the first row of the
        table block a 前10名 heading announces."""
        tables: List[Tuple[int, List[_Holder]]] = []
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()
            if stripped.startswith("|"):
                block_start = i == 0 or not lines[i - 1].strip().startswith("|")
                header = (_is_holder_header(stripped)
                          or self._two_row_header(lines, i))
                if header or (block_start and self._announced(lines, i)):
                    kind, holders, end = self._parse_table_at(
                        lines, i,
                        context=(self._context(lines, i) if header
                                 else self._heading_context(lines, i)))
                    if kind != _KIND_OTHER:
                        tables.append((kind, holders))
                    i = max(end, i + 1)
                    continue
            i += 1
        return tables

    @staticmethod
    def _two_row_header(lines: List[str], idx: int) -> bool:
        """Two consecutive LABEL rows spell 股东名称 column by column — the
        label's first / last character dropped to the row below or above
        (``股东名|股东性|持股比`` over ``称|质|例``; ``东名称|东性质`` over
        ``股|股``): the first row is the table's header, its second level
        follows. Neither row carries a number (a holder's count, a
        shareholder total) — a label row only."""
        if not lines[idx].strip().startswith("|"):
            return False
        j = idx + 1
        while (j < len(lines) and lines[j].strip().startswith("|")
               and set(_joined(_row_cells(lines[j].strip()))) <= set("-: ")):
            j += 1                     # the |---| separator between the levels
        if j >= len(lines) or not lines[j].strip().startswith("|"):
            return False
        upper = _row_cells(lines[idx].strip())
        lower = _row_cells(lines[j].strip())
        if any(_cell_numbers(c) for c in upper + lower):
            return False
        for above, below in zip(upper, lower):
            a, b = above.replace(" ", ""), below.replace(" ", "")
            if "股东名称" in (a + b, b + a):
                return True
        return False

    @staticmethod
    def _announced(lines: List[str], idx: int) -> bool:
        """A 前10名 heading sits right above the table block that starts
        at ``idx`` (the heading may be a text line, a table row or
        picture text). A note row that merely mentions 前10名 (``前10名
        无限售流通股股东之间…的说明``) announces nothing — and neither does a
        mention that sits above a FINANCIAL STATEMENT's title (the 转融通
        heading announced the balance sheet two titles below it, and the
        sheet was read as the float list; 2026-12-06). Any other title
        between the mention and the table is no boundary: the running
        footer, a unit caption, a ``股东总数`` sub-heading and the previous
        table's note heading all print there in the genuine layouts."""
        for back in range(idx - 1, max(-1, idx - 1 - _HEADING_REACH), -1):
            text = lines[back].strip()
            if not text:
                continue
            flat = text.replace("|", "")
            if _RE_HEADING_STOCK.search(flat):
                return not _RE_NOTE_ROW.search(text)
            if _RE_STATEMENT_TITLE.search(flat):
                return False
        return False

    @staticmethod
    def _heading_context(lines: List[str], idx: int) -> str:
        """The announcing heading and the lines between it and the table
        block that starts at ``idx``."""
        parts: List[str] = []
        for back in range(idx - 1, max(-1, idx - 1 - _HEADING_REACH), -1):
            text = lines[back].strip()
            if text:
                parts.append(text.replace("|", "").replace(" ", "").replace("<br>", ""))
            if _RE_HEADING_STOCK.search(text.replace("|", "")):
                break
        return "".join(reversed(parts))

    @staticmethod
    def _context(lines: List[str], header_idx: int, span: int = 6) -> str:
        """The text right above a table's header row (the section heading,
        or the previous holder's wrapped tail fused with the next table's
        heading) — where the float list is often named. A PROSE line is not
        context (longer than ``_PROSE_LINE_CHARS``): a paragraph between two
        sections — a bond issuance note naming a 可转债 — must not name the
        shareholder table under it (2026-12-06, 000301 2021H1: ten full-list
        holders parsed, filed as no holder list and dropped); neither is a
        converter comment line."""
        parts: List[str] = []
        for back in range(header_idx - 1, max(-1, header_idx - 1 - span), -1):
            text = lines[back].strip()
            if not text or _RE_MD_COMMENT.match(text):
                continue
            if (not text.startswith("|") and len(text) > _PROSE_LINE_CHARS):
                continue
            parts.append(text.replace("|", "").replace(" ", "").replace("<br>", ""))
        return "".join(reversed(parts))

    @staticmethod
    def _pick_list(tables: List[Tuple[int, List[_Holder]]], list_type: int
                   ) -> List[_Holder]:
        """The report's list of one kind. A top-10 list holds
        _LIST_MAX_ROWS holders — a table that yielded more ran past its
        end (into the 董监高 / 限售 table that follows), so it is no
        candidate while a table that fits exists — or its issuer printed
        the tie group at the tenth place past the ten (seven holders of
        one count at 000063; 牧原 prints eleven): when NO table fits, the
        rows after the tenth are admitted one by one while each reads as
        the list's own next line (:func:`_overflow_row`). Among the
        candidates the one with the most rows wins (the first on ties). A
        list printed across a page break arrives as two half tables when
        its repeated header did not read as the same header: the halves
        are joined in PRINT order, a holder counted once (the longest
        half taken first put 000617 2019FY's top two holders at ranks 9
        and 10); when only scraps fit and a table runs past the ten, that
        table is the list by itself."""
        same = [holders for kind, holders in tables if kind == list_type]
        if not same:
            return []
        fitting = [h for h in same if len(h) <= _LIST_MAX_ROWS]
        longest = max(map(len, fitting)) if fitting else 0
        if not fitting or longest < _COMPLETE_LIST_MIN:
            # no table fits, or only scraps do: a table that runs past the
            # ten is the list by itself
            long = max(same, key=len)
            if len(long) > _LIST_MAX_ROWS:
                return _admit_overflow(long[:_LIST_MAX_ROWS],
                                       long[_LIST_MAX_ROWS:])
        if longest >= _LIST_MAX_ROWS:
            return max(fitting, key=len)[:_LIST_MAX_ROWS]
        parts = ([h for h in fitting if len(h) >= 2]
                 if longest >= _COMPLETE_LIST_MIN else same)
        merged = _merge_print_order(parts)
        return _admit_overflow(merged[:_LIST_MAX_ROWS],
                               merged[_LIST_MAX_ROWS:])

    def _header_after(self, lines: List[str], heading_idx: int) -> Optional[int]:
        """The first holder-table header row after a fund heading marker
        (None when no holder-shaped table follows — a TOC echo)."""
        for i in range(heading_idx + 1,
                       min(len(lines), heading_idx + 1 + _MAX_TABLE_SCAN)):
            stripped = lines[i].strip()
            if stripped.startswith("|") and _is_holder_header(stripped):
                return i
        return None

    def _grammar_cells(self, line: str) -> List[str]:
        """One table row → the cells the holder-row grammar reads (the
        row-cell pipeline: numbers and ratios rejoined, fused cells
        expanded, the next section's rank cut, interleaved lines
        de-interleaved against the registry's known names)."""
        return _deinterleave_cells(_cut_rank_section(_expand_fused_cells([
            _cut_fund_note(c)
            for c in _join_cut_ratio(
                _merge_split_numbers(_row_cells(line)))])), self._known)

    def _parse_table_at(self, lines: List[str], start_idx: int, *,
                        context: str = "") -> Tuple[int, List[_Holder], int]:
        """Parse the holder table that starts at ``start_idx`` (its header
        row, or — for a table whose header row the converter lost — its
        first row) → (list kind, holders, the line index the table ended
        at). The table runs through its header levels and across a page
        break (blank lines, the folio, the running footer, a converter
        comment, its own repeated header) and ends at a note row, at
        prose, or at the next table's header — rendered as a row, often
        fused with the previous holder's wrapped tail, which is kept."""
        start_raw = lines[start_idx].strip()
        start_cells = _row_cells(start_raw)
        is_header = _is_holder_header(start_raw)
        n_cols: Optional[int] = len(start_cells) if is_header else None
        start_text = _joined(start_cells)
        # A NOTE BLOCK fused into the header row (the annual layouts stack
        # the notes right above the float table's header): the table's own
        # vocabulary is the row's BOTTOM lines — the note text above them
        # is no evidence of the list
        note_fused = bool(is_header and "<br>" in start_raw
                          and _is_note_fused(start_text))
        head_text = ("".join(_row_depth_texts(start_raw))
                     if note_fused else start_text)
        top_text = head_text       # the table's own first rows (a statement's
        raw: List[List[str]] = []  # column vocabulary shows here)
        # the FIRST holder's row printed under the header's labels inside
        # the same cells (``持有人名称`` over ``罗乜宁``): it is the table's
        # first data row, though the scan starts at the header
        fused_first = _fused_header_data_row(start_raw) if is_header else None
        if fused_first is not None:
            raw.append(self._grammar_cells("|" + "|".join(fused_first) + "|"))
        # The table's FIRST HOLDER ROW printed where its header row was lost
        # with it: the page cut right under the header, and the converter
        # prints the |---| separator under the first data row instead
        # (``|武汉华中科技大产业集团有限公司|49,386,563|…`` over ``|---|``).
        # It is a data row — it used to be read as the header and dropped,
        # and the list lost its first holder (every rank after it shifted;
        # 2026-12-06).
        start_info = (None if is_header
                      else _row_info(self._grammar_cells(start_raw)))
        data_start = bool(
            start_info is not None and start_info.has_values
            and start_info.name_idx >= 0
            and any(v >= _COUNT_MIN for v in _flatten(start_info.cells)))
        if data_start:
            raw.append(start_info.cells)
        note_tails: set[int] = set()   # raw rows that may close a CUT name only
        gap = 0               # blank / folio / footer lines since the last row
        in_header = not data_start   # header levels precede the first holder
                                    # row — none before a data start row
        i = start_idx + 1
        end = min(len(lines), start_idx + 1 + _MAX_TABLE_SCAN)
        while i < end:
            stripped = lines[i].strip()
            if not stripped.startswith("|"):
                if stripped and not _is_page_furniture(stripped):
                    break       # prose: the table run is over
                gap += 1
                if gap > _MAX_TABLE_GAP:
                    break
                i += 1
                continue
            cells = self._grammar_cells(stripped)
            joined = _joined(cells)
            i += 1
            if set(joined) <= set("-: "):
                continue        # |---| separator row
            info = _row_info(cells)
            if in_header and not info.has_values:
                # before the first holder row: header levels (their labels
                # name the list), and — for a table whose header row the
                # converter lost — the remnant of the holder whose row it
                # lost with it
                if ((n_cols is None and (i - 1 == start_idx
                                         or _heading_hits(cells) >= 1))
                        or _is_header_level(cells)):
                    head_text += joined
                    continue
            if len(raw) < 3:
                top_text += joined
            # A note row ends the table — but 不适用 is also a STATUS cell
            # inside holder rows (质押或冻结数量), so those cells are not
            # read as the note marker, and neither is a holder row's own
            # NAME (``…有限公司及其一致行动人``): the markers sit in a
            # note row's label cell. A row that is itself the next
            # table's header (a note fused with it) ends this table AT it,
            # so the scan starts the next table there.
            if info.has_values and info.name_idx >= 0:
                marker_cells = cells[:info.name_idx] + cells[info.name_idx + 1:]
            else:
                marker_cells = cells
            if _ROW_EXCLUDE.search("".join(
                    c.replace("不适用", "") for c in marker_cells)):
                # the note's heading may be printed on the row that still
                # carries the last holder's wrapped name tail: keep the tail
                tail = _note_row_tail(cells)
                if tail:
                    note_tails.add(len(raw))
                    raw.append(tail)
                # the note block fused with the NEXT table's header: the
                # scan starts that table at this row
                if _is_header_row(joined) or _is_holder_header(stripped):
                    i -= 1
                break
            if _is_boundary_row(cells, joined, has_values=info.has_values):
                pieces = _boundary_pieces(cells)
                if any(pieces):
                    raw.append(pieces)   # the holder text ahead of the heading
                if gap and (n_cols is None or abs(len(cells) - n_cols) <= 1) and (
                        _header_signature(joined) == _header_signature(head_text)):
                    # the same list continues after a page break, its
                    # header repeated: read on
                    gap = 0
                    in_header = True
                    head_text = joined
                    continue
                if _is_header_row(joined) or _is_holder_header(stripped):
                    i -= 1
                break
            if not info.has_values and _joined(cells) in _CLASS_SCRAP:
                continue    # the 股份种类 column's wrapped line on its own
            raw.append(cells)
            if info.has_values:
                gap = 0
                in_header = False
            if len(raw) >= _MAX_TABLE_ROWS:
                break
        if data_start:
            name_col: Optional[int] = start_info.name_idx   # its own name cell
        elif n_cols:
            name_col = (_start_name_col(start_raw) if note_fused
                        else _header_name_col(start_cells))
        else:
            name_col = 0
        grouper = _HolderGrouper(name_col, self._known)
        for idx, cells in enumerate(raw):
            if not grouper.add(_row_info(cells),
                               strict_tail=idx in note_tails):
                break
        holders: List[_Holder] = []
        groups: List[_HolderGroup] = []
        for group in grouper.finish():
            parsed = _parse_holder_row(group, fund_table=False)
            if parsed is None or not parsed[0]:
                continue
            name = _salvage_name(parsed[0])
            if name:
                name = _strip_name_debris(name, self._known)
            if name:
                holders.append((name, parsed[1], parsed[2], parsed[3]))
                groups.append(group)
        _repick_row_counts(holders, groups)
        if _RE_STATEMENT_HEAD.search(top_text):
            return _KIND_OTHER, holders, i
        return _table_kind(head_text, context, holders), holders, i

    @staticmethod
    def normalize_name(text: str) -> str:
        """The registry's name-as-id normalization — one shared impl."""
        return normalize_holder_name(text)

    @staticmethod
    def _parse_date(text: str) -> Optional[date]:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return None

    @staticmethod
    def _sse_period_end(announcement: date) -> date:
        """The SSE XBRL ``REPORT_DATE`` is the ANNOUNCEMENT date of the
        stock's latest periodic report, not the period it covers (2026-12-07
        corpus fact: every one of the 238 payloads carries its H1-2026
        announcement date, 07-30..08-31 — none a period end). Map it to the
        period end the announced report covers: the nearest Q1/H1/Q3/FY end
        at or before the announcement (an 08-29 announcement is an H1 report
        → 06-30; a January announcement is the prior year's FY → 12-31).
        Keeps stats.sec_holder_positions.report_date a period end for the
        SSE structured rows too (the SZSE PDF rows already are)."""
        candidates = [date(announcement.year, month, day)
                      for _ord, (month, day) in TAG_PERIOD_END.values()]
        candidates.append(date(announcement.year - 1, 12, 31))
        return max(d for d in candidates if d <= announcement)

    @classmethod
    def parse_sse_payload(cls, code: str, payload: dict) -> List[HolderRow]:
        """Ingest one SSE structured top-10 payload (the JSON the
        downloads.stock.sse.holders service writes)."""
        rows: List[HolderRow] = []
        for rank, h in enumerate(payload.get("holders") or [], start=1):
            rd = cls._parse_date(str(h.get("REPORT_DATE") or ""))
            if rd is None:
                continue
            rows.append(HolderRow(
                code=code,
                sec_type=SEC_TYPE_STOCK,
                report_date=cls._sse_period_end(rd),
                list_type=0,
                rank=rank,
                holder_name=cls.normalize_name(str(h.get("NAME") or "")),
                hold_shares=h.get("NUMBER_END"),
                hold_ratio_pct=h.get("RATIO"),
            ))
        return rows

    @staticmethod
    def report_date_from_tag(tag: str) -> Optional[date]:
        """``2026H1`` / ``2025FY`` / ``2026Q3`` → the period end date."""
        m = re.match(r"^(\d{4})(Q1|H1|Q3|FY)$", tag)
        if not m:
            return None
        _, (month, day) = TAG_PERIOD_END[m.group(2)]
        return date(int(m.group(1)), month, day)

# ---------------------------------------------------------------------------
# Dividend facts (分红) — DividendExtractor over the SAME markdown the
# holder pass reads. Only the SZSE stock corpus carries them (H1/FY; the
# quarterly stock reports have none — corpus fact, 2026-12-03). Three fact
# shapes (the 2026-12-03 corpus study): the distribution PLAN (预案, prose
# sentences), the IMPLEMENTATION dates (执行情况, prior-year section), and
# the near-three-year ANNUAL SUMMARY rows (年度汇总, small tables). All
# matching runs against whitespace-collapsed, noise-stripped text — the
# converter's <br> wraps, ** bolding and intra-number spaces vanish there.
# ---------------------------------------------------------------------------

# kind codes (label_dim 'stock_report_dividend_kind')
KIND_PLAN = STOCK_REPORT_DIVIDEND_KIND_CODE["plan"]
KIND_IMPLEMENTATION = STOCK_REPORT_DIVIDEND_KIND_CODE["implementation"]
KIND_ANNUAL_SUMMARY = STOCK_REPORT_DIVIDEND_KIND_CODE["annual_summary"]

# the implementation section's heading (bold-wrapped years flatten away):
# （2）2019年度分红派息方案执行情况
_RE_IMPL_HEADING = re.compile(r"(\d{4})年度分红派息方案执行情况")

# the near-three-year tables (FY): the 2-col 方案 table rows are per-year
# PLAN restatements (kind 0), the 7-col 现金分红情况 rows are annual
# SUMMARIES (kind 2). 累计 aggregate rows have no \d{4} year cell and drop.
_RE_SUMMARY_TABLES = re.compile(
    r"(?:近|过去)三年(?:的)?(现金分红情况|分红派息方案)")

# the plan sentence (front matter 重要提示 + the 第五节 section):
# 公司2020年度分红派息预案：… / 提交2020年度利润分配方案如下：…
# The qualifier after the year carries every wording the corpus prints
# (2026-12-06 probe, 002001/000333/000708 md): plain 年度 (annual),
# 年度 after another 年 (restated 年年度权益分派), 半年度 (the H1 interim
# plan — the seq design explicitly separates it from the FY plan),
# 年末 (the FY plan's own wording), 中期 (mid-year). Optional (a bare
# "2025年利润分配方案为" still matches); the (为|如下|[:：]) tail keeps
# mentions like 《2024年度利润分配预案》 out.
_RE_PLAN_SENTENCE = re.compile(
    r"公司(\d{4})年(?:年度|半年度|中期|末|度)?"
    r"(?:利润分配|权益分派|分红派息)(?:预案|方案)[:：]")
_RE_PLAN_ALT = re.compile(
    r"(\d{4})年(?:年度|半年度|中期|末|度)?"
    r"(?:利润分配|权益分派|分红派息)(?:预案|方案)(?:为|如下|[:：])")
# The yearless board sentence every H1/FY report opens its dividend
# section with — "公司经本次董事会审议通过的利润分配预案为：…" — its
# year is the report's own period year (the tag's). It offers the same
# (year, PLAN) key the explicit-year matches use; non-null-wins folds
# them (the section's 详细情况说明 restates the front matter).
_RE_PLAN_BOARD = re.compile(
    r"公司经本次董事会审议通过的利润分配(?:预案|方案)为")

# the plan window scanned after a marker (the sentence runs ~300 chars)
_PLAN_WINDOW = 500

# fact regexes (collapsed text)
_RE_PER10 = re.compile(
    r"每10股[^0-9]{0,20}?([0-9][0-9,]*(?:\.[0-9]+)?)元")
_RE_BONUS = re.compile(r"送(?:红股)?(?:比例)?[:：为]?([0-9]+(?:\.[0-9]+)?)股")
_RE_CONVERT = re.compile(r"转增(?:比例)?[:：为]?([0-9]+(?:\.[0-9]+)?)股")
_RE_TOTAL = re.compile(
    r"(?:拟)?合计派发现金股[息利](?:总额)?(?:人民币)?"
    r"([0-9][0-9,]*(?:\.[0-9]+)?)")
_RE_RATIO = re.compile(r"占[^%。]{0,50}?净利润[^%。%]{0,6}比例(?:为)?"
                       r"([0-9]+(?:\.[0-9]+)?)%")
_RE_DATE = "([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日"
_RE_RECORD_DATE = re.compile("股权登记日[为是]?" + _RE_DATE)
_RE_EX_DATE = re.compile("除息日[为是]?" + _RE_DATE)
_RE_PAY_DATE = re.compile("派息日[为是]?" + _RE_DATE)
# page furniture (dropped before prose joins — a mid-sentence split
# otherwise breaks the fact phrases)
_RE_FURNITURE = re.compile(r"^第[0-9]+页共[0-9]+页$")
_RE_PLAN_YEAR = re.compile(r"([0-9]{4})年度")


def _flat_line(line: str) -> str:
    """The collapsed matching view: inline noise + pipes + ALL whitespace
    stripped (dates keep their digits: 2020 年 8 月 13 日 → 2020年8月13日)."""
    return re.sub(r"\s+", "", clean_md_line_no_pipes(line))


def _merge_split_cells(cells: list[str]) -> list[str]:
    """_merge_split_numbers plus the bold-split PERCENT artifact: a short
    integer cell followed by a cell starting ``.NN%`` is ONE percent
    (``108`` + ``.01%`` → ``108.01%`` — the 近三年 table's restated
    payout ratios, 2026-12-03 probes)."""
    out = _merge_split_numbers(cells)
    merged: list[str] = []
    i = 0
    while i < len(out):
        cell = out[i]
        nxt = out[i + 1] if i + 1 < len(out) else None
        if (nxt is not None and re.match(r"^[0-9]{1,3}$", cell)
                and re.match(r"^\.[0-9]+%$", nxt)):
            merged.append(cell + nxt)
            i += 2
            continue
        merged.append(cell)
        i += 1
    return merged


def _first(pattern: re.Pattern[str], text: str) -> Optional[float]:
    m = pattern.search(text)
    return float(m.group(1).replace(",", "")) if m else None


def _total_cash(text: str) -> Optional[float]:
    """_first(_RE_TOTAL) plus the abbreviated-sentence unit: the column
    is 元 (the full-digit sentences), but the plan prose also prints
    合计派发现金117.99亿元 / 13,953百万元 (2026-12-06, the newly-matched
    plan sentences) — the scale word following the number converts."""
    m = _RE_TOTAL.search(text)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    tail = text[m.end():]
    if tail.startswith("亿"):
        v *= 1e8
    elif tail.startswith("百万"):
        v *= 1e6
    elif tail.startswith("万"):
        v *= 1e4
    return v


_RE_ADJUSTED_PER10 = re.compile(
    r"调整至(?:人民币)?([0-9][0-9,]*(?:\.[0-9]+)?)元")
_RE_PER10_PRETAX = re.compile(
    r"每10股派送人民币([0-9][0-9,]*(?:\.[0-9]+)?)元")


def _impl_per10(text: str) -> Optional[float]:
    """The implementation section's PRE-TAX per-10 amount. The span also
    states per-10 values that are NOT the distribution's pre-tax figure —
    the share-count adjustment (由人民币10.45元调整至人民币10.166131元 —
    the adjusted value IS the implemented truth) and the per-investor-class
    after-tax/net figures (实际每10股派现金人民币9.149518元, 每10股补缴税款
    …元) — so prefer the explicit adjusted restatement, then the plan-style
    派送人民币 pre-tax phrase, then the first loose 每10股 match."""
    m = _RE_ADJUSTED_PER10.search(text)
    if m:
        return float(m.group(1).replace(",", ""))
    found = _RE_PER10_PRETAX.findall(text)
    if found:
        return float(found[0].replace(",", ""))
    found = _RE_PER10.findall(text)
    if not found:
        return None
    return float(found[0].replace(",", ""))


def _date_after(pattern: re.Pattern[str],
                text: str) -> Optional[date]:
    m = pattern.search(text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


class DividendExtractor:
    """Markdown → StockReportDividendRow extraction (keyword pass)."""

    def parse_stock_dividends_md(self, code: str, tag: str,
                                 md: str) -> list[StockReportDividendRow]:
        """Extract the stock report's dividend facts (H1/FY only — the
        caller gates on the tag; quarterlies carry no dividend section).
        ``seq`` is the report's own period ordinal, which keeps re-parses
        idempotent and separates an H1 interim plan from the FY plan."""
        m = re.match(r"^(\d{4})(Q1|H1|Q3|FY)$", tag)
        if not m:
            return []
        seq_year = int(m.group(1))
        seq = TAG_PERIOD_END[m.group(2)][0]
        lines = md.splitlines()
        clean = [clean_md_line(ln) for ln in lines]
        flat = [_flat_line(ln) for ln in lines]
        headings = [ln.lstrip().startswith("#") for ln in clean]

        # the doc-title furniture repeats on every page — drop its exact
        # flat text from the prose join (title = the first heading line)
        title_flat = next((f for f, h in zip(flat, headings) if h), "")

        candidates: dict[tuple[int, int], StockReportDividendRow] = {}

        def offer(year: int, kind: int, **facts) -> None:
            """Merge one fact batch into (year, kind); non-null wins so
            the front-matter sentence and the 第五节 restatement fuse."""
            key = (year, kind)
            updates = {k: v for k, v in facts.items() if v is not None}
            if key in candidates:
                candidates[key] = candidates[key].model_copy(
                    update=updates)
            else:
                candidates[key] = StockReportDividendRow(
                    code=code, dividend_year=year, kind=kind, seq=seq,
                    **updates)

        # --- 1. the plan sentences (whole-prose scan) -------------------
        prose_parts = [
            f for f, c, h in zip(flat, clean, headings)
            if not h and "|" not in c and f
            and not _RE_FURNITURE.match(f)
            and (not title_flat or f != title_flat)
        ]
        prose_text = "".join(prose_parts)
        for marker in (_RE_PLAN_SENTENCE, _RE_PLAN_ALT):
            for m in marker.finditer(prose_text):
                year = int(m.group(1))
                window = prose_text[m.start(): m.start() + _PLAN_WINDOW]
                if "不派现" in window and _RE_PER10.search(window) is None:
                    continue
                offer(year, KIND_PLAN,
                      per_10_cash=_first(_RE_PER10, window),
                      bonus_shares_per_10=_first(_RE_BONUS, window),
                      conversion_per_10=_first(_RE_CONVERT, window),
                      total_cash=_total_cash(window),
                      payout_ratio_pct=_first(_RE_RATIO, window))
        for m in _RE_PLAN_BOARD.finditer(prose_text):
            window = prose_text[m.start(): m.start() + _PLAN_WINDOW]
            if "不派现" in window and _RE_PER10.search(window) is None:
                continue
            offer(seq_year, KIND_PLAN,
                  per_10_cash=_first(_RE_PER10, window),
                  bonus_shares_per_10=_first(_RE_BONUS, window),
                  conversion_per_10=_first(_RE_CONVERT, window),
                  total_cash=_total_cash(window),
                  payout_ratio_pct=_first(_RE_RATIO, window))

        # --- 2. implementation sections (heading spans) -----------------
        for idx, (f, h) in enumerate(zip(flat, headings)):
            if not h:
                continue
            m = _RE_IMPL_HEADING.search(f)
            if not m:
                continue
            end = next((j for j in range(idx + 1, len(headings))
                        if headings[j]), len(lines))
            span = "".join(flat[idx + 1: end])
            offer(int(m.group(1)), KIND_IMPLEMENTATION,
                  per_10_cash=_impl_per10(span),
                  bonus_shares_per_10=_first(_RE_BONUS, span),
                  conversion_per_10=_first(_RE_CONVERT, span),
                  total_cash=_total_cash(span),
                  payout_ratio_pct=_first(_RE_RATIO, span),
                  record_date=_date_after(_RE_RECORD_DATE, span),
                  ex_date=_date_after(_RE_EX_DATE, span),
                  pay_date=_date_after(_RE_PAY_DATE, span))

        # --- 3. the near-three-year tables (heading spans) ---------------
        for idx, (f, h, c) in enumerate(zip(flat, headings, clean)):
            if not h:
                continue
            m = _RE_SUMMARY_TABLES.search(f)
            if not m:
                continue
            kind = (KIND_ANNUAL_SUMMARY if m.group(1) == "现金分红情况"
                    else KIND_PLAN)
            end = next((j for j in range(idx + 1, len(headings))
                        if headings[j]), len(lines))
            for line in clean[idx + 1: end]:
                stripped = line.strip()
                if not stripped.startswith("|"):
                    continue
                cells = _merge_split_cells(_split_row(stripped))
                joined_cells = "".join(cells)
                if set(joined_cells) <= set("-: "):
                    continue  # |---| separator row
                ym = _RE_PLAN_YEAR.match(cells[0])
                if not ym:
                    continue  # the 累计 aggregate row (no plain year cell)
                year = int(ym.group(1))
                if kind == KIND_PLAN:
                    body = "".join(cells[1:])
                    offer(year, KIND_PLAN,
                          per_10_cash=_first(_RE_PER10, body),
                          bonus_shares_per_10=_first(_RE_BONUS, body),
                          conversion_per_10=_first(_RE_CONVERT, body))
                else:
                    cash: Optional[float] = None
                    ratio: Optional[float] = None
                    for cell in cells[1:]:
                        pct = _parse_ratio_pct(cell)
                        if pct is not None:
                            ratio = pct  # the LAST percent cell wins
                            continue
                        if cash is None:
                            cash = _parse_number(cell)
                    offer(year, KIND_ANNUAL_SUMMARY,
                          total_cash=cash, payout_ratio_pct=ratio)

        # --- 4. materialize (one row per (year, kind); an all-None batch
        #     — a marker with no parseable facts — is no row) -------------
        rows = [row for row in candidates.values()
                if any(getattr(row, f) is not None for f in _FACT_FIELDS)]
        rows.sort(key=lambda r: (r.dividend_year, r.kind))
        return rows


# the fact fields an all-None check walks (the row's identity fields
# code/dividend_year/kind/seq are always set)
_FACT_FIELDS = (
    "per_10_cash", "bonus_shares_per_10", "conversion_per_10",
    "total_cash", "payout_ratio_pct", "record_date", "ex_date",
    "pay_date")
