#!/usr/bin/env python3
"""AZ-KB: restore direct playback registrations from exact accepted 21 Dec inventory.
No media writes, transcoding, cache changes, service/worker changes, or catalog/ACL writes.
"""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from werkzeug.test import EnvironBuilder
from werkzeug.utils import send_file

ROOT = Path("/mnt/qnap-obuchenie")
DB = Path("/var/lib/az-baze/auth.db")
APP = Path("/opt/az-baze-auth")
BLOBS = {"knowledge_catalog.py":"5913a73639f517f48737a80667ef3007940a374c",
         "knowledge_video_compat.py":"0aadec2e8fd3347a93ccb61689e42870cecb214b"}
# Report AZ-VIDEO-COMPAT-20261221-200040-4b36da.txt, exact original SHA-256:
REPORT_SHA256 = "412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b"
# Its only 250 COMPATIBLE rows. IDs are existing catalog stable IDs, not filenames.
# Fields: entry ID, byte size, Windows local mtime converted with observed UTC+07,
# pixel format, historical FastStart result. Existing 69 verified rows are not in this scope.
MANIFEST_TEXT = r'''[["69c95eddb689ed4f371d8e98d7eca8f0",127955284,1682842472,"yuv420p","YES"],["ffc4a0d353dd56d2bca591812d78e2eb",17786389223,1682808212,"yuv420p","YES"],["91f772f10e51a777b718994e6180dbd6",12960914823,1704796796,"yuv420p","NO"],["bc23e3ac0471e1b91847e58c73689654",12958401893,1704804348,"yuv420p","NO"],["a3e94398fcb16e255e03a0198b1bf980",326655029,1753262383,"yuv420p","YES"],["76a73ae5ef90631c291c3430fc3106b6",351413136,1753262363,"yuv420p","YES"],["3cc92a69d17ef793bddc1ecaf2672e13",1729657574,1753262211,"yuv420p","NO"],["403506f00a4555b0048328b3fcf2ffdd",198280545,1753262226,"yuv420p","YES"],["b2e8bfc397645fa7b3d34b36f1e23406",10944448927,1753339285,"yuv420p","NO"],["af018fb20da4cb40142e4229ca9c2b9b",326474816,1753262260,"yuv420p","YES"],["55158e56dd25f1ee6307289f34684286",1012407244,1753262333,"yuv420p","YES"],["4ba38a90186aa4ffb8e8a0ccca3cedbe",2392411022,1794070902,"yuv420p","YES"],["084a9dbbdec58fafcc3c6d28e19efaec",2249613513,1646816379,"yuv420p","YES"],["987803e3937edb4e2b8af7be68a2b8d1",3357568030,1646821074,"yuv420p","YES"],["06916e50a2932a49332e7104b1c5dda6",3998955599,1646826178,"yuv420p","YES"],["62a644619ffe1183c06bc1fbfd8fa6bb",696464387,1696339024,"yuv420p","NO"],["b83c9fb1917733f30c8bfbe6c8f4e641",794470464,1696333904,"yuv420p","NO"],["7a1857793c432f6cbabf09bdd908d393",65411412,1696333284,"yuv420p","NO"],["25df889ecac41d402621764f785038ae",478649343,1696333698,"yuv420p","NO"],["623de169eaa3e467e1e8c2575f7be32e",497101409,1696333762,"yuv420p","NO"],["1424d962822ce5caec4030144141bf73",1352766414,1696334568,"yuv420p","NO"],["ffd3a67021c7f080607a68a5fa18cd31",176918311,1696333398,"yuv420p","NO"],["fbefc187e44924d3ec12b2fc92a48f2e",411340622,1696333694,"yuv420p","NO"],["17462884127c8a40013ce2d6e58fba88",242234351,1696333884,"yuv420p","NO"],["a9932a60b94eaa51788034c36fab21c3",1102524142,1696340852,"yuv420p","NO"],["ce7d197db3a6e61eefe287f102ffd5c0",722393441,1696340832,"yuv420p","NO"],["cb9047a44670d3a9f9ad1e3e6dd81c54",325183414,1696328008,"yuv420p","NO"],["a416b2178a415626006391ea9de46067",69404338,1696327908,"yuv420p","NO"],["e49e404865ab291e0f65bebbe6bde33d",84473377,1696327960,"yuv420p","NO"],["e7375bfc591a70d5dd31e6ae58ab177e",319466377,1696326230,"yuv420p","NO"],["e816371af01a0763d1d3fe46da169444",16311257,1696326594,"yuv420p","NO"],["e72de06023a90c567a56dbb675b8f022",41069698,1696326636,"yuv420p","NO"],["1a671ae02f0d27d6551c32289d28b3d7",227066199,1696326856,"yuv420p","NO"],["d91289016333a719994d331404483483",461968985,1696327298,"yuv420p","NO"],["63dfabefa5fc89c956345aaf6eea606c",730827718,1696327816,"yuv420p","NO"],["db80fa82858e304b3f9b6e838da76745",37479939,1696327334,"yuv420p","NO"],["4c8b83c4bc50b169719641cf280f4bc6",160509068,1696327494,"yuv420p","NO"],["95e10f1c13ce6e07a9f7366f37131961",97951656,1696327594,"yuv420p","NO"],["77f9e8e15bdf7833ba2c352150e9e2dc",309104084,1696324574,"yuv420p","NO"],["750ab09cb137bd973b6792a219a5eb2b",549249920,1696325910,"yuv420p","NO"],["5ec5816972aca5521701f8088beede59",828245949,1696326370,"yuv420p","NO"],["bb64282aa0d378cef3561983d40bfa82",3867206423,1696410748,"yuv420p","NO"],["748ce38a0a3285e00fabaab73be3df6f",543830819,1696412594,"yuv420p","YES"],["587efa133aa179f999c9d3e08e2642c2",7898731,1696412798,"yuv420p","YES"],["738d6d35edf242992497a0352d722d2a",1800387692,1696412804,"yuv420p","NO"],["4336d012ca7b42242e85e3f0e0b86292",3832056781,1696413410,"yuv420p","NO"],["ffde5badca042f1b9848009e8b0d897d",720811284,1696414596,"yuv420p","YES"],["5fbbc21ccaddea58912227bf8c7429d5",866823830,1696414868,"yuv420p","YES"],["2626c7199de9c381c518cc706c2e9e6d",703203885,1696415250,"yuv420p","YES"],["590a69a2457fbbbcac5c8d6a143a9720",444884613,1696415588,"yuv420p","YES"],["a14bca53c4c8d9b022e31b9092ea5ea7",656194893,1696415792,"yuv420p","YES"],["3301278f88f09bef9820bdb5fbf30d51",133227282,1696416140,"yuv420p","NO"],["4f6ba95fe7ec8578a72a91ddc047ce1a",184440975,1696416266,"yuv420p","NO"],["d916f7e0d0328ee936664fbdeb960b8d",184440975,1696416360,"yuv420p","NO"],["2ce546f6e382cdf6f4dee12456a09142",108994106,1696482049,"yuv420p","YES"],["7130c2d64cc6cd166fe64393d5281ee5",384725582,1696482569,"yuv420p","YES"],["3ca0a029836c551fc2eb8f83750f4124",1170075625,1696483633,"yuv420p","NO"],["617beececc7658fecfecbef181b2f382",45218861,1696553837,"yuv420p","YES"],["2cfebc73fb93edb538aa7f98aac0b3ba",3401896637,1696506127,"yuv420p","NO"],["20210598f6bd87defb924ed8e7dd6f35",2168696634,1696504500,"yuv420p","NO"],["f6db46ec042cba7b5f990d4bb859e93a",1040757760,1696512705,"yuv420p","YES"],["d24b39302c2ead921dced3b80e95f2c2",757245912,1696554918,"yuv420p","YES"],["2840f6c6c39350f9a656f3d1776cb48d",280499603,1696554846,"yuv420p","YES"],["9668a53edcc8212d598c89a59bed571b",407563907,1696554306,"yuv420p","YES"],["fb9fee05ffa090f6f1749bb38a930bcb",790961592,1696555331,"yuv420p","YES"],["cb602ddb0c6cd882c29d1e43a3393bb1",2140846935,1696555589,"yuv420p","NO"],["f54cd9c6c4ce0029256522ac25e88506",548843651,1696555533,"yuv420p","YES"],["dbd8696a0c1b2780d62946be59189f99",2050259511,1635401396,"yuv420p","YES"],["c40e5e417aa2697c746542a257cec134",3967345477,1635403743,"yuv420p","YES"],["be6ba0f5a786bff5a785afadbf2c2539",3924775297,1635403920,"yuv420p","YES"],["1bdf34010af0adb55b779f591d1d27ec",2752553642,1648641741,"yuv420p","YES"],["ce6ef7e43d663be59195c91e3bfda2f1",2550738156,1648200466,"yuv420p","YES"],["a698ce9ac4f14e208075b592bb5db108",1579766825,1722478278,"yuvj420p","NO"],["6a9223896d4a767529556d50d4a9cfc4",350586475,1722480887,"yuvj420p","NO"],["e08fccec5fc6d355ef5ca18aae5c68be",922328616,1722482654,"yuvj420p","NO"],["be5d7ea35ea54420344ba9f0abcdb4e8",754691071,1722483367,"yuvj420p","NO"],["00db01fe0377d7557b045977295f75e9",539373805,1722483259,"yuvj420p","NO"],["ccd39b75403702468d4236623bddf3cc",2042716889,1722484335,"yuvj420p","NO"],["5f37ae8b3e9c22b9c18d527dc9b26f68",2370577536,1722489866,"yuvj420p","NO"],["ab9debef11936962238aa88ce40007cb",751353892,1722485146,"yuvj420p","NO"],["0a420254720a52e83c3d3f70359be0d3",2060358138,1722489584,"yuvj420p","NO"],["d56106057c026093590ea5c85ac3eea4",1074800538,1722488532,"yuvj420p","NO"],["45b55095ec76a3308db542657ae24a04",3405511349,1722490194,"yuvj420p","NO"],["e5491b0b13bfcc15ba7adbdec669ca22",80029498,1722487260,"yuvj420p","NO"],["9a11a358e9669d0c562c522a8e3f6c04",11582927700,1733845629,"yuv420p","NO"],["b050dae35771a91a9c1f7895e12a1197",77026533,1733828511,"yuv420p","NO"],["c0d91d244d334f7cf909c68c2e8887f2",11572388713,1733845514,"yuv420p","NO"],["1be0a525b8953f5ea05e8b19e53d7fab",1233979674,1659666677,"yuv420p","YES"],["976c2dffa0e0685dd5fb5ba07dfa9d13",646419773,1659666675,"yuv420p","YES"],["4553ff5281b576d70ecbf66f94935960",1233979674,1664787229,"yuv420p","YES"],["e10dbb25ab1a80dfc011d373f2241ae5",646419773,1664788208,"yuv420p","YES"],["86048db140bb7797923653086f1d6e91",574016720,1664788792,"yuv420p","YES"],["6b1401f33380a0e580957c719bada09e",129358711,1680780015,"yuv420p","YES"],["7b39d6f536f29a21f34d732266fd9106",1631273326,1646635207,"yuv420p","YES"],["d029ffd5401b221affcce67c01170f1e",2119841419,1652764243,"yuv420p","YES"],["4e6235fd90a785b12ae9c62d0f1d0212",885432200,1653296917,"yuv420p","YES"],["5700f68f45d4561d3ecefdc03f7cc709",1266825980,1654131846,"yuv420p","YES"],["6123e70fddddb7d3f2932e294e20c7d9",1020934279,1654508612,"yuv420p","YES"],["f05130edf504e8a6ee6b447a7a6f54dd",997910792,1655083018,"yuv420p","YES"],["1595fcdd4d2b1105b54d3669ef435a90",1869007970,1655695855,"yuv420p","YES"],["1f3cf0309fb9f312ec4bed4c4f6dadc1",1463962973,1647341038,"yuv420p","YES"],["a5801898c92d988c3535dbe1adddc970",1972807214,1648027685,"yuv420p","YES"],["30b3dc435290e6d5fa2ea825b5d94a92",1463962973,1647261380,"yuv420p","YES"],["b9dfe64787effd227198b5bedb6788d4",1824524583,1648634979,"yuv420p","YES"],["a888d69024ac307ef35eea7e8e1141c8",1744420004,1649140724,"yuv420p","YES"],["91f36314378e45a5c323d157419d42d7",1992197020,1649667448,"yuv420p","YES"],["5ef9786ada736aa8fac12e4c12e41080",1911715917,1651030163,"yuv420p","YES"],["64ac9674aafaac6218b1d05d22f65e88",1547690305,1652232118,"yuv420p","YES"],["9ff59f44ff9e9d2fa4f259d2bde3275b",1174528038,1652412026,"yuv420p","YES"],["8653afa3cb8edb5d5d5e089273695a17",308251696,1671171069,"yuv420p","YES"],["6617f4da9b8fd5b8f628a83b01441f48",305327198,1671172483,"yuv420p","YES"],["96de85b508e9c46b29dfeb96fa03ab78",205636684,1671172089,"yuv420p","YES"],["52becc715c141f5866b543ffafaba99a",216024154,1671171864,"yuv420p","YES"],["50a5f935ad510720bdf3c96a4cc360b7",1121819720,1671173916,"yuv420p","YES"],["007d9c4ca613d5565314568dfc14c79a",1346985689,1671188629,"yuv420p","YES"],["a6fbcd303741f4b6f2a0dd362e2b3160",1123679483,1671189528,"yuv420p","YES"],["9bd527b929a76a74ce062233660a15dc",515147268,1672129600,"yuv420p","YES"],["5eff015c8550e00b4e0d4f5e7744cac2",1065534193,1636006774,"yuv420p","YES"],["cce01877edd0ed28b0ca4ff45f563e3d",1181473477,1635408133,"yuv420p","YES"],["6e763070e67cd7d278254c35647f7c6f",1308738729,1668394195,"yuv420p","YES"],["ec334f45f7a1c904e5c1ec39411282e4",746856733,1668394229,"yuv420p","YES"],["77ca5a7a2ee9643043a438d95e01175a",39120678,1635419811,"yuv420p","YES"],["b0909df2aac34c61c5800b37c0fa348a",2950675997,1635409767,"yuv420p","YES"],["111db287996a7257528c5a093c5a8a3a",368059445,1639211994,"yuv420p","YES"],["8f8aa3b8e46cc351b5c163aaf61af228",1154450038,1639222896,"yuv420p","YES"],["2ec930e8c4b5b5e0515bd479ea0aa00d",1042804083,1639212813,"yuv420p","YES"],["a78a49945d152ad38d94c0fbd8fce882",982729505,1639212795,"yuv420p","YES"],["1711a12f7289277b12cfac8812a2efdd",969239989,1639215285,"yuv420p","YES"],["3e88a002f4251e03e3ffe4036ea0a1d0",1030034303,1639215439,"yuv420p","YES"],["cb9fca63cad9fe3035204bb6fa2d9d16",1030034303,1639217214,"yuv420p","YES"],["26c2157a3d39cbdb92af771475c76ab0",916600917,1639217150,"yuv420p","YES"],["e710e16fb23d8838732c0e5ee5840ac5",997024218,1639222804,"yuv420p","YES"],["5f1d625ea7e5f312a451ed07f3ed42c0",818132514,1639222635,"yuv420p","YES"],["f546b8e20845d03d3c3996bed74298e0",1578824445,1635408871,"yuv420p","YES"],["7fa5c42d624ce4fb512c8cceb603a314",1400819719,1635408535,"yuv420p","YES"],["7ff4172ad190e2e10a36a5a18c8d0c99",920304906,1636013782,"yuv420p","YES"],["4a41de0b381df136e84a723a135e18dc",2000178559,1635409325,"yuv420p","YES"],["6a88caeb1ac591a0f63f84cda7298d2a",1262084331,1635408319,"yuv420p","YES"],["15effaab3c28a9acfeac978d1e131b34",394590727,1651318729,"yuv420p","YES"],["82995fada0b13e85aacd3ef4ae54daf4",335255748,1651319341,"yuv420p","YES"],["123f24573c7187e4ec47149c85828ba3",451178695,1651319050,"yuv420p","YES"],["4dbb38a1fa431149fb28b1e92d5540a8",1419055189,1654840172,"yuv420p","NO"],["a8caa1e785a246a320be3bb90d7e81a7",1499111242,1656323520,"yuv420p","NO"],["15c9ab8b31ced07065b8ccf56891d30d",315861040,1649414971,"yuv420p","YES"],["d17f0083057f5a109859461341beba30",16857516910,1654506992,"yuvj420p","NO"],["cee73da90025e9138e4ded3f3b7aa46e",1984201376,1653872325,"yuv420p","NO"],["74ace038cd3ef4e16fd3429322233f13",1558649084,1653884162,"yuv420p","NO"],["c3634f54db4c179ffa45229d2be2c9b6",1187854664,1653891833,"yuv420p","NO"],["f97dd4abe5cff95e7a96e356561a3d7f",1429230084,1653892065,"yuv420p","NO"],["20d0508fa2d6969d1ec5a6adc69ddf3c",1079839097,1653891686,"yuv420p","NO"],["32bf280cf6fd49b573c4aae4da8e356d",1786659215,1653892328,"yuv420p","NO"],["7c0b29e5da7089fa56ee5427105aa229",1470263592,1654584595,"yuv420p","NO"],["04bdbce3a8022b1686edf3fa010a5989",513936913,1653890846,"yuv420p","NO"],["2f55ad62d823f0dd321d0905a944cb7e",1750852276,1653892323,"yuv420p","NO"],["63d05748a1e8ac827cc59cd34cd5c006",3726142082,1726563457,"yuv420p","NO"],["99be62c6cdb6c0b599b7c0acb7c37003",1712977622,1726563802,"yuv420p","NO"],["8c5da1fb287e48704949db9c7d76a263",4245097059,1726563774,"yuv420p","NO"],["0a7a2bc8db2d9aea04da73d8f76beabe",6470017359,1726563969,"yuv420p","NO"],["f0d32c8ab94638d1db754999d31529cf",6332396798,1726564109,"yuv420p","NO"],["9fb332669f49cd2899e0c9a90edff655",6628104869,1726564239,"yuv420p","NO"],["a6aef986e5ac90bb601dd0f5be9f6f85",814307604,1764732850,"yuv420p","YES"],["ce60aee6f86c5efd260ca4d1c6bfe52b",722557940,1671196305,"yuv420p","NO"],["82f75b8c2fe0dfbefa84c5982ecc2f26",928449956,1671196553,"yuv420p","NO"],["0dac8e1c9d088f6e68e35914c515763e",514807217,1696309813,"yuvj420p","NO"],["8e6aa64044c2b215048776320dab3de4",630322547,1697436769,"yuvj420p","NO"],["a0f29594049136c8b83089d4fa423cdb",2802095000,1697443882,"yuvj420p","NO"],["143cbf414ced059b0a32dcbc005ed297",785831174,315507600,"yuvj420p","YES"],["f8db7c42d27eb460483eb515a7d12eb2",1050895455,315507600,"yuvj420p","YES"],["26f489cb4f3e3c4b7114e8aa9f94323a",985728625,315507600,"yuvj420p","YES"],["af7f53230e98591448158f465f282ac8",570845531,315507600,"yuvj420p","YES"],["274dc4102927f7dce6a3f793c05cb7a9",514807217,1696309813,"yuvj420p","NO"],["2ebbe188bbfc2285346c5086c699e9f9",1313686883,1696328024,"yuvj420p","NO"],["f0d1f183fb8783768c47f8917b5287f6",1443954598,1696343615,"yuvj420p","NO"],["105a795e44664904525e8137b7fa37c1",2076137685,1737534474,"yuv420p","YES"],["e02552a515195da86f8e852aadd5e765",3698104861,1737647450,"yuv420p","YES"],["932bed2ceb194a63c81bc53827d412a0",1573734046,1737648052,"yuv420p","YES"],["88ec3d26150a1c7ee9ce6dd6e7a287a7",5172165811,1737565200,"yuv420p","YES"],["34c43ff1e52587391f968357553bdc77",3115097382,1737567370,"yuv420p","YES"],["02d829d7f16e38dbba34090c4394ccce",1764156069,1737568240,"yuv420p","YES"],["842bcc90a7b6a41909245a2e33943392",2694503810,1737603366,"yuv420p","YES"],["d2169f1fb1e11a16b61492381a8880c3",2816980465,1737617958,"yuv420p","YES"],["3f54b10e7b8d08e3579add2e906d469d",744806279,1737618332,"yuv420p","YES"],["7e931bf4cbcf9f2e49c71c2f8db54265",1304340661,1737619438,"yuv420p","YES"],["74e92c362e91dde8c45859a2e1b14b9f",2389482489,1737625894,"yuv420p","YES"],["470de83883bcb2d6bd75ad109a96c01a",445349229,1649235032,"yuv420p","NO"],["387cdedfbcd87ecd1cf919f8dfad9b00",329099527,1649234956,"yuv420p","NO"],["58b7285cd49e8c0a312fb68d8fa959f0",1281130823,1649662776,"yuv420p","NO"],["0d926e7afaa2abdd839cf77e694cd28e",257637796,1649662143,"yuv420p","YES"],["3d15d7cf6c280fe9bb7ed9113a2ac125",364823224,1650268560,"yuv420p","NO"],["bb75547d62a19393e6e3bfe2e5afa574",869357880,1650268941,"yuv420p","NO"],["2e7b8446dd37ca88446d8bb95211d45e",559648268,1649662346,"yuv420p","YES"],["fc0c802e01814fb384f4e95b896b84da",832037659,1737649036,"yuv420p","YES"],["a413f80fb525e0f6de8674c1e7d2c353",234235549,1737656406,"yuv420p","YES"],["5413a3e9c0bc5774f808478e4bccfab9",117396642,1737656366,"yuv420p","YES"],["5fd642cc3a14b56503bfc3e02aa7fa22",2858160600,1737649792,"yuv420p","YES"],["90a7e8df4c28f94eba1ef6ddb47a6baf",587819703,1737650476,"yuv420p","YES"],["41054be9a98ae1032c2c87be7ffc2575",866904703,1737650846,"yuv420p","YES"],["5fdb3db19cc8a4ce04883bcb88bbb9b6",768195144,1737651164,"yuv420p","YES"],["ee62a458038218fde9c9168169e469d9",566458892,1737651760,"yuv420p","YES"],["fd82b5f77c9bc466f28f22bb41435d27",658175314,1737652020,"yuv420p","YES"],["5aef87add5e062072055e08e516ecabc",1708989856,1737653374,"yuv420p","YES"],["64230bfce07accf7b8f2ee81cef208a5",1608283605,1737654016,"yuv420p","YES"],["9d08e3202dc2835561cca3522dc91c47",357064082,1690513920,"yuv420p","YES"],["53ff049e2d73d19f6b391ab5b73e5c42",512038359,1691588713,"yuvj420p","NO"],["907c3a11873e26fb88b6fe37dd909219",2207085077,1691735781,"yuvj420p","NO"],["38b6b20df2020e6493b123025b035927",3459402748,1691759652,"yuvj420p","NO"],["04f06c30697209a8174d0723884b299e",2528664861,1691676869,"yuvj420p","NO"],["d8f5b01556e24a7ffcf6214b54249dbb",303145804,1691845005,"yuvj420p","NO"],["9327460c16f7428d27ea0e3e98a94ab6",3434953354,1692014609,"yuvj420p","NO"],["b14bcfff1684a3e519191e15307bf785",2035051675,1662116654,"yuv420p","NO"],["3dbe76083e0c4913bea5ee6ab0a5f99c",1519623850,1662112543,"yuv420p","NO"],["908433b20e8b6b509de7ca95bbd3352e",1469585628,1662113945,"yuv420p","NO"],["ccc9f9b06110f58c86d48f112393d84e",1996527417,1662115360,"yuv420p","NO"],["20789d5efbe2479ee919236a5d58666b",2498761188,1690289595,"yuvj420p","NO"],["3095453338ca3588a4d656fbb8defcd2",2322806629,1690284626,"yuvj420p","NO"],["1a4011fdbd92519091cde6074943eee3",2945959932,1690287199,"yuvj420p","NO"],["dc59e388e7cde18331fee78300e00703",2767978277,1691558875,"yuvj420p","NO"],["3a3270e3fc3ada619c392951871de3bf",3026814280,1691556105,"yuvj420p","NO"],["c7e46ee6094ec249c37ad8f4a22251f7",4066710468,1689923857,"yuvj420p","NO"],["d54ef2d4e8815263c9781fee5e97181a",2573104315,1689918857,"yuvj420p","UNKNOWN"],["553e234a8fdbb776478487594db0b30b",3310315872,1690288459,"yuvj420p","UNKNOWN"],["5488d6702d54ded86bf190d81ee398a2",2767978277,1691657849,"yuvj420p","NO"],["db6623ef07e81d0d27dda0bdaaa71cbd",4333916396,1723863229,"yuvj420p","NO"],["6deb07c0313558b2f0067a47ee729a6a",2875002376,1724551047,"yuvj420p","NO"],["df96e18cdede40f8923e8aa9a8c6fbae",4533332111,1724555792,"yuvj420p","NO"],["0a7afcb3cb7cb36f127b5c9cbe1b2fd6",5591046738,1725787742,"yuvj420p","NO"],["a0918cf9a224856f09ac1e201bd36388",4500767095,1723810405,"yuvj420p","NO"],["5e999fd9ed019198c63b1028b75277ad",3978798066,1690881533,"yuvj420p","NO"],["ff5e8a6e69a2826534c773cd7f2e5763",4924416812,1690531577,"yuvj420p","NO"],["1cba673561307896de7d487ce5fd3173",4409146936,1690544455,"yuvj420p","NO"],["a1f5b3d28ad24c67a5b0b53af480949b",5674745345,1690444076,"yuvj420p","NO"],["1189d11035f51319a50bc31f70df1086",3284551465,1690447845,"yuvj420p","NO"],["97d4f36f3b1d26752dbad38f2479add5",6290445493,1690455904,"yuvj420p","NO"],["86726bbcb1f6bcb04ebc57dcf3076746",3617832553,1691578829,"yuvj420p","NO"],["ab1cd58ea8a6135ad80859f22f69fb83",6663177923,1690464797,"yuvj420p","NO"],["24d993a46bc8b1aa221a9455c247fcc0",3070216640,1690517942,"yuvj420p","NO"],["85a6777050d5278668375b49a8ab366e",2920735641,1691487485,"yuvj420p","NO"],["a051eacc99468d68f1c218125b94b813",3753953670,1690524024,"yuvj420p","NO"],["9a6be3b08c2abb04368097b943c11605",946443748,1761559399,"yuv420p","NO"],["35955c65dc417cc9f034520e8a630bd1",6326840285,1745821350,"yuv420p","NO"],["f304536a6708f934c7cd9ab40983364e",5676762267,1793393777,"yuv420p","YES"],["5db8b68524d84ca745109b0259e564ca",1275023092,1793428256,"yuv420p","YES"],["9911df0b5039ef278dc5e14499f62772",5271544046,1793442239,"yuv420p","YES"],["6930d5d05c83b55433830ea3ccc4e6b2",289624276,315507600,"yuv420p","YES"],["0910066cc2bdf2a2817c095d194c42c7",5090053171,1793467157,"yuv420p","YES"],["0caf26062b4df5ac2147071e19d8b0c4",2399505729,1793548852,"yuv420p","YES"],["0e811ee2eb0267cb6c9b3f1ae69b3e61",4757250439,1793621283,"yuv420p","YES"],["55630ad32e40aff9eb09c036fe758aae",1850019712,1793681948,"yuv420p","YES"],["b0763ae0398fcfd84a6fc5252fe6f3ca",3577177510,1793695545,"yuv420p","YES"],["12874d4f69f9db329aa83f757b6ec60c",3204244748,1793705651,"yuv420p","YES"]]
'''
MANIFEST_SHA256 = "778547ad1fd150da109b5c0b2fca4763058cdc461ff8e7da0266922ab63b5166"
MANIFEST = json.loads(MANIFEST_TEXT)
COLUMNS = {
 "knowledge_entries": ("id","relative_path","parent_path","name","entry_type","extension","media_kind","size_bytes","modified_at","hidden","indexed_at"),
 "knowledge_policies": ("relative_path","allow_download","updated_at","updated_by"),
 "knowledge_video_compat": ("entry_id","relative_path","source_size","source_mtime","status","requested_at","updated_at","last_accessed_at","codec_name","pix_fmt","output_size","error"),
}
KNOWN = {"6930d5d05c83b55433830ea3ccc4e6b2", "403506f00a4555b0048328b3fcf2ffdd", "69c95eddb689ed4f371d8e98d7eca8f0"}

def say(message):
    print(message, flush=True)

def require(condition, reason):
    if not condition: raise RuntimeError(reason)

def sid(path):
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]

def manifest_guard():
    require(hashlib.sha256(MANIFEST_TEXT.encode()).hexdigest()==MANIFEST_SHA256,"MANIFEST_SHA256")
    require(len(MANIFEST)==250 and len({r[0] for r in MANIFEST})==250,"MANIFEST_SCOPE")
    require(sum(r[1] for r in MANIFEST)==497060221610,"MANIFEST_BYTES")
    require(KNOWN <= {r[0] for r in MANIFEST},"MANIFEST_KNOWN_EXAMPLES")
    require(collections.Counter(r[4] for r in MANIFEST)=={"YES":127,"NO":121,"UNKNOWN":2},"MANIFEST_FASTSTART")
    for eid,size,mtime,pixel,fast in MANIFEST:
        require(re.fullmatch(r"[a-f0-9]{32}",eid) and type(size) is int and size>64
                and type(mtime) is int and mtime>0
                and pixel in ("yuv420p","yuvj420p"),"MANIFEST_ROW")

def guard_mount():
    fs=json.loads(subprocess.check_output(
        ["findmnt","-J","-M",str(ROOT),"-o","TARGET,SOURCE,FSTYPE,VFS-OPTIONS"],encoding="utf-8",timeout=5))["filesystems"]
    require(len(fs)==1 and fs[0].get("target")==str(ROOT)
            and fs[0].get("source")=="//192.168.0.233/обучение"
            and fs[0].get("fstype")=="cifs"
            and "ro" in fs[0].get("vfs-options","").split(","),"QNAP_MOUNT_GUARD")
    route=subprocess.check_output(["ip","-4","route","get","192.168.0.233"],text=True,timeout=5)
    require("dev az-qnap " in route,"QNAP_VPN_GUARD")

def service_identity():
    pid=subprocess.check_output(["systemctl","show","az-baze-auth","-p","MainPID","--value"],text=True,timeout=5).strip()
    require(pid.isdigit() and int(pid)>0,"NO_LIVE_SERVICE")
    proc=Path("/proc")/pid
    status={line.split(":",1)[0]:line.split(":",1)[1].split()
            for line in (proc/"status").read_text().splitlines() if ":" in line}
    env=dict(item.split(b"=",1) for item in (proc/"environ").read_bytes().split(b"\0")
             if item.startswith((b"AZBAZE_DB=",b"AZBAZE_KNOWLEDGE_ROOT=")))
    require(Path(os.fsdecode(env.get(b"AZBAZE_DB",os.fsencode(DB)))).resolve()==DB,"DB_PATH_GUARD")
    require(Path(os.fsdecode(env.get(b"AZBAZE_KNOWLEDGE_ROOT",os.fsencode(ROOT))))==ROOT,"ROOT_PATH_GUARD")
    return int(status["Uid"][1]),int(status["Gid"][1]),list(map(int,status["Groups"]))

@contextlib.contextmanager
def as_service(uid,gid,groups):
    old_groups,old_gid=os.getgroups(),os.getegid()
    os.setgroups(groups)
    try:
        os.setegid(gid)
        try:
            os.seteuid(uid)
            yield
        finally:
            os.seteuid(0)
    finally:
        os.setegid(old_gid)
        os.setgroups(old_groups)

def schema_guard(c):
    for table,cols in COLUMNS.items():
        require(tuple(r[1] for r in c.execute("PRAGMA table_info("+table+")"))==cols,"SCHEMA_GUARD="+table)
        require(not c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(table,)).fetchall(),"TRIGGER_GUARD="+table)
    for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        q='"'+name.replace('"','""')+'"'
        for fk in c.execute("PRAGMA foreign_key_list("+q+")"):
            require(fk[2] not in COLUMNS and name not in COLUMNS,"FOREIGN_KEY_GUARD="+name)

def snapshot(c):
    return {t:[tuple(r) for r in c.execute("SELECT * FROM "+t+" ORDER BY "+cols[0])]
            for t,cols in COLUMNS.items()}

def indexed(data,table):
    return {row[0]:row for row in data[table]}

def ro(path):
    c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=10)
    c.execute("PRAGMA query_only=ON")
    return c

def check_entry(row,receipt):
    eid,size,mtime,pixel,fast=receipt
    require(row is not None,"CATALOG_MISSING")
    path=PurePosixPath(row[1])
    require(row[0]==eid==sid(row[1]) and row[1]==path.as_posix()
            and not path.is_absolute() and len(path.parts)>1
            and path.parts[0]!="Скляров" and all(
                p not in (".","..") and not p.startswith(("._","@"))
                and p.casefold() not in ("оригиналы","зуботехническое обучение")
                for p in path.parts),"PATH_GUARD")
    require(row[2]==path.parent.as_posix() and row[3]==path.name
            and row[4]=="file" and row[5]==path.suffix.lower()==".mp4"
            and row[6]=="video" and row[9]==0,"CATALOG_NOT_VISIBLE_MP4")
    require(row[7]==size,"CATALOG_SIZE_MISMATCH")
    require(row[8] is not None and abs(int(row[8])-mtime)<=1,"CATALOG_MTIME_MISMATCH")
    return ROOT/path

def signature(state,entry):
    return state is not None and (state[1],state[2],str(state[3]))==(entry[1],entry[7],str(entry[8]))

def state_decision(state,entry):
    if state is None: return "REGISTER_MISSING"
    if not signature(state,entry): return "STATE_SIGNATURE_MISMATCH"
    if state[4]=="source_ok": return "ALREADY_SOURCE_OK"
    if state[4] in ("pending","error","evicted"): return "RESTORE_"+state[4].upper()
    if state[4] in ("ready","probing","converting"): return "PRESERVE_"+state[4].upper()
    return "UNKNOWN_STATE"

def check_ranges(path,size):
    # Local Werkzeug range reads (two 32-byte ranges only). No public HTTP
    # request, no media processing, no application import or worker.
    for start in (0,size-32):
        with contextlib.closing(EnvironBuilder(path="/",headers={"Range":f"bytes={start}-{start+31}"})) as e:
            response=send_file(path,e.get_environ(),mimetype="video/mp4",
                               download_name=path.name,conditional=True,etag=True,max_age=0)
            try:
                require(response.status_code==206 and response.headers.get("Content-Range")==
                        f"bytes {start}-{start+31}/{size}","LOCAL_RANGE_RESPONSE")
                response.direct_passthrough=False
                require(len(response.get_data())==32,"LOCAL_RANGE_BYTES")
            finally:
                response.close()

def on_timeout(signum,frame):
    raise TimeoutError("MEDIA_READ_TIMEOUT")

def check_media(entry,receipt):
    path=check_entry(entry,receipt)
    require(path.resolve(strict=True)==path,"SOURCE_SYMLINK_OR_DRIFT")
    st=path.stat()
    require(stat.S_ISREG(st.st_mode) and st.st_size==receipt[1]
            and str(int(st.st_mtime))==str(entry[8])
            and abs(int(st.st_mtime)-receipt[2])<=1,"SOURCE_FINGERPRINT_MISMATCH")
    check_ranges(path,st.st_size)
    last=path.stat()
    require((st.st_ino,st.st_size,st.st_mtime_ns)==(last.st_ino,last.st_size,last.st_mtime_ns),
            "SOURCE_CHANGED_DURING_READ")

def verify_scope(data):
    entries=indexed(data,"knowledge_entries")
    states=indexed(data,"knowledge_video_compat")
    verified={}
    outcomes={}
    signal.signal(signal.SIGALRM,on_timeout)
    for i,rec in enumerate(MANIFEST,1):
        eid=rec[0]
        try:
            signal.setitimer(signal.ITIMER_REAL,30)
            entry=entries.get(eid)
            check_entry(entry,rec)
            decision=state_decision(states.get(eid),entry)
            if decision in ("STATE_SIGNATURE_MISMATCH","UNKNOWN_STATE") or decision.startswith("PRESERVE_"):
                outcomes[eid]=decision
            else:
                check_media(entry,rec)
                verified[eid]=(entry,rec)
                outcomes[eid]="VERIFIED_"+decision
        except (RuntimeError, ValueError, OSError) as exc:
            # No files or paths in status report.
            outcomes[eid]=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
        if i%10==0 or i==len(MANIFEST):
            say(f"MEDIA_CHECK={i}/{len(MANIFEST)}; VERIFIED={len(verified)}")
    return verified,outcomes

def prepare_transaction(c,backup_data,verified,initial):
    c.execute("BEGIN IMMEDIATE")
    try:
        schema_guard(c)
        before=snapshot(c)
        entries=indexed(before,"knowledge_entries")
        states=indexed(before,"knowledge_video_compat")
        backed_entries=indexed(backup_data,"knowledge_entries")
        backed_states=indexed(backup_data,"knowledge_video_compat")
        outcomes=dict(initial)
        changed=set()
        now=datetime.datetime.now(datetime.timezone.utc).isoformat()
        for eid,(entry,rec) in verified.items():
            state=states.get(eid)
            if entries.get(eid)!=entry or backed_entries.get(eid)!=entry:
                outcomes[eid]="CATALOG_CHANGED_AFTER_CHECK"
                continue
            decision=state_decision(state,entry)
            if decision=="ALREADY_SOURCE_OK" or decision.startswith("PRESERVE_"):
                outcomes[eid]=decision
                continue
            if state!=backed_states.get(eid):
                outcomes[eid]="STATE_CHANGED_AFTER_BACKUP"
                continue
            if decision=="REGISTER_MISSING":
                c.execute("INSERT INTO knowledge_video_compat VALUES("+",".join("?"*12)+")",
                          (eid,entry[1],entry[7],entry[8],"source_ok",now,now,None,"h264",rec[3],None,None))
            elif decision in ("RESTORE_PENDING","RESTORE_ERROR","RESTORE_EVICTED"):
                cur=c.execute("UPDATE knowledge_video_compat SET status='source_ok',updated_at=?,codec_name='h264',pix_fmt=?,output_size=NULL,error=NULL WHERE entry_id=? AND status=?",
                              (now,rec[3],eid,state[4]))
                require(cur.rowcount==1,"UPDATE_COUNT")
            else:
                outcomes[eid]=decision
                continue
            changed.add(eid)
            outcomes[eid]=decision
        after=snapshot(c)
        require(after["knowledge_entries"]==before["knowledge_entries"],"CATALOG_CHANGED")
        require(after["knowledge_policies"]==before["knowledge_policies"],"POLICIES_CHANGED")
        require([r for r in after["knowledge_video_compat"] if r[0] not in changed]==
                [r for r in before["knowledge_video_compat"] if r[0] not in changed],"UNRELATED_VIDEO_STATE_CHANGED")
        final=indexed(after,"knowledge_video_compat")
        for eid in changed:
            row=final[eid]
            entry,rec=verified[eid]
            require(signature(row,entry) and row[4]=="source_ok" and row[8]=="h264"
                    and row[9]==rec[3] and row[10] is None and row[11] is None,"POSTCONDITION")
        guard_mount()
        c.commit()
        return changed,outcomes
    except BaseException:
        c.rollback()
        raise

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",required=True,choices=["AZ-KB-RESTORE250-778547AD"])
    parser.parse_args()
    require(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","HOST_GUARD")
    os.umask(0o077)
    manifest_guard()
    for name,expected in BLOBS.items():
        raw=(APP/name).read_bytes()
        blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        require(blob==expected,"RUNTIME_BLOB_MISMATCH="+name)
    guard_mount()
    identity=service_identity()
    uid,gid,groups=identity
    worker=subprocess.run(["systemctl","show","az-baze-knowledge-video-worker.service",
                           "-p","LoadState","-p","ActiveState","-p","SubState"],text=True,capture_output=True,timeout=5)
    say("WORKER_READ_ONLY="+worker.stdout.strip().replace("\n",";"))
    say("REPORT_SHA256="+REPORT_SHA256+"; MANIFEST_SHA256=PASS; SCOPE=250; NO_CONVERSION")
    with as_service(uid,gid,groups):
        with contextlib.closing(ro(DB)) as c:
            c.execute("BEGIN")
            schema_guard(c)
            data=snapshot(c)
        states=indexed(data,"knowledge_video_compat")
        say("STATE_BEFORE="+json.dumps(collections.Counter(states[x[0]][4] if x[0] in states else "MISSING" for x in MANIFEST),sort_keys=True))
        verified,initial=verify_scope(data)
    guard_mount()
    require(service_identity()==identity,"SERVICE_IDENTITY_CHANGED")
    if not verified:
        for eid,reason in initial.items(): say("SKIP="+eid+"; "+reason)
        raise RuntimeError("NO_VERIFIED_FILES")
    if not any(initial[eid] != "VERIFIED_ALREADY_SOURCE_OK" for eid in verified):
        changed=set()
        outcomes={eid:("ALREADY_SOURCE_OK" if reason=="VERIFIED_ALREADY_SOURCE_OK" else reason)
                  for eid,reason in initial.items()}
        say("BACKUP=NOT_NEEDED_NO_WRITES")
    else:
        wal=Path(str(DB)+"-wal")
        need=2*(DB.stat().st_size+(wal.stat().st_size if wal.exists() else 0))+64*1024*1024
        require(shutil.disk_usage(DB.parent).free>need,"INSUFFICIENT_BACKUP_SPACE")
        backup=Path(tempfile.mkdtemp(prefix="knowledge-restore250-",dir=DB.parent))
        os.chown(backup,uid,gid)
        dest=backup/"auth-before-restore250.db"
        with as_service(uid,gid,groups):
            with contextlib.closing(ro(DB)) as source,contextlib.closing(sqlite3.connect(dest)) as target:
                source.backup(target)
                require(target.execute("PRAGMA quick_check").fetchall()==[("ok",)],"BACKUP_CHECK_FAILED")
                schema_guard(target)
                backup_data=snapshot(target)
            say("BACKUP="+str(dest))
            with contextlib.closing(sqlite3.connect(DB,timeout=10,isolation_level=None)) as c:
                c.execute("PRAGMA foreign_keys=ON")
                changed,outcomes=prepare_transaction(c,backup_data,verified,initial)
    ok=set(changed)|{eid for eid,v in outcomes.items() if v=="ALREADY_SOURCE_OK"}
    for eid,reason in outcomes.items():
        if eid not in ok: say("SKIP="+eid+"; "+reason)
    for eid in sorted(KNOWN):
        say("SAMPLE="+eid+"; "+outcomes[eid])
    say("RESULT="+json.dumps(collections.Counter(outcomes.values()),sort_keys=True))
    say(f"RESTORE250={'PASS' if len(ok)==250 else 'PARTIAL'}; READY_DIRECT={len(ok)}/250; UPDATED={len(changed)}; "
        f"ALREADY={len(ok)-len(changed)}; LOCAL_RANGE_206={len(verified)}/250")
    say("CATALOG_UNCHANGED; ACL_UNCHANGED; UNRELATED_VIDEO_STATE_UNCHANGED; QNAP_READ_ONLY; ORIGINALS_NOT_ACCESSED; CONVERSION=NONE; SERVICE_RESTART=NONE; WORKER_CHANGES=NONE; LIVE_BROWSER_PLAYBACK=PENDING")

if __name__=="__main__":
    main()
