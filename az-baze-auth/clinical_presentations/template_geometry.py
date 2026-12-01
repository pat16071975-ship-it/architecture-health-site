"""Exact source geometry without any private picture, video, text or patient bytes.

Original local reference: закрытый клинический эталон PPTX (30 slides).
Coordinates: PowerPoint EMU, image/video/text shape order as in PPTX.
This is source geometry, NOT an approved two-date placement or a slot mapping.
"""
from __future__ import annotations

from dataclasses import dataclass

REFERENCE_SHA256 = "6f927afb929b0b606bbab869f0c5a02fa899ba7df2a7ab71985829dafc199ecb"
CANVAS_EMU = (12192000, 6858000)

# p = embedded picture; m = video media; t = text. No media or text contents.
# The ":" separates the type from x,y,width,height in exact EMU integers.
RAW = """
01:t:6978884,3278124,5113259,584775;t:8831634,3791181,1407758,369332;t:7421088,6270137,4228850,369332;p:290962,218531,6360611,6420938
02:p:135888,94128,2947208,6669744;p:9195815,94128,2860297,6669743;p:6248890,94128,2825756,6669744;p:3235986,94128,2860014,6669744
03:p:8515833,803811,3676167,5250378;p:3434292,803811,5195976,5245257;p:0,803811,3434292,5250377
04:p:3395409,640977,5401182,5576044;p:8473706,640978,3718294,5576045;p:0,605119,3572087,5647762
05:p:6136911,0,3715347,6858000;p:2339742,0,3496282,6858000
06:p:4152835,3693334,4445565,1908977;p:4152834,1335618,4445565,1908978;p:0,1335618,4045602,1908976;p:8705639,1335617,3486361,1908977;p:0,3693336,4045602,1908976;p:8705639,3693335,3486361,1908977
07:p:5800966,1205753,6391034,4494434;p:0,1205753,5738450,4494434
08:m:4620800,439271,3508309,6236994;m:507429,439271,3508310,6236996;m:8402790,439271,3505316,6231674;t:869576,27554,2951257,369332;t:6298447,27554,3661323,369332
09:m:6276418,1324428,2664434,4736772;m:161843,1324428,2664433,4736771;m:3187113,1324428,2664435,4736772;t:723303,709053,1541512,369332;t:7053611,763561,1110047,369332;t:3959753,763561,1119153,369332;m:9365722,1324428,2664435,4736772;t:10351530,763561,692818,369332
10:m:8197352,312824,3505697,6232351;m:4295535,312823,3505698,6232351;t:9422748,0,1054904,369332;t:5344126,0,1067856,369332;m:425504,312822,3505698,6232351;t:1293335,0,1770036,369332
11:p:0,250526,12192000,6356947
12:p:0,250526,12192000,6356947
13:p:0,250526,12192000,6356947
14:p:5936851,704769,6255149,5552596;p:0,704769,5760008,5552596
15:p:951782,275785,10288436,6306430
16:p:160978,588023,11870043,5681954
17:p:272231,181645,11647538,6494710
18:p:761255,118600,10669489,6620799
19:p:785071,37626,10621857,6782747
20:p:468736,190287,11254527,6477426
21:p:339738,372119,11512524,6113761
22:p:443434,190287,11305131,6477425
23:p:378246,174828,11435508,6508344
24:p:932729,37626,10326541,6782747
25:p:945482,0,10301035,6858000
26:p:1433644,0,9324712,6858000
27:p:1511920,0,9168159,6858000
28:p:523097,66205,11145805,6725589
29:p:494518,1633287,11202963,3591426
30:p:1346225,896192,9499550,5065616
""".strip()


@dataclass(frozen=True)
class ReferenceShape:
    kind: str
    x: int
    y: int
    width: int
    height: int


def load_reference_geometry() -> tuple[tuple[ReferenceShape, ...], ...]:
    slides = []
    for expected, line in enumerate(RAW.splitlines(), 1):
        slide, payload = line.split(":", 1)
        if int(slide) != expected:
            raise RuntimeError("Reference slide order has changed")
        shapes = []
        for packed in payload.split(";"):
            kind, coordinates = packed.split(":", 1)
            xywh = tuple(map(int, coordinates.split(",")))
            if kind not in {"p", "m", "t"} or len(xywh) != 4:
                raise RuntimeError("Invalid source geometry")
            x, y, w, h = xywh
            if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > CANVAS_EMU[0] + 1000 or y + h > CANVAS_EMU[1] + 1000:
                raise RuntimeError("Reference shape outside source canvas")
            shapes.append(ReferenceShape(kind, x, y, w, h))
        slides.append(tuple(shapes))
    if len(slides) != 30:
        raise RuntimeError("Expected exactly 30 original slides")
    return tuple(slides)
