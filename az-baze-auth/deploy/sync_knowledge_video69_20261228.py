#!/usr/bin/env python3
"""AZ-KB: narrow 69-video catalogue adoption, no media or rights writes."""
import contextlib
import datetime
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import stat
import struct
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo
from werkzeug.test import EnvironBuilder
from werkzeug.utils import send_file

ROOT = Path("/mnt/qnap-obuchenie")
DB = Path("/var/lib/az-baze/auth.db")
APP = Path("/opt/az-baze-auth")
BLOBS = {"knowledge_catalog.py":"5913a73639f517f48737a80667ef3007940a374c",
         "knowledge_video_compat.py":"0aadec2e8fd3347a93ccb61689e42870cecb214b"}
# 43 R4, 21 R5, 3 R8, 2 R7, all accepted PLACED receipts:
# R4 c4aae78d972a0b8e1e622b1332f6b1a3a7a43ad1603f55de211b85a47f2e0d90
# R5 5f2d4a57c16ffd99e7581139590f910961ea11ee79a2f9e3b2ea2ab80734432b
# R8 d7e1beef92435947c9f24f7ab3ab7e5af660df44107ae34703f6071c0e55f8a0
# R7 b81487f4d41e869588434ef8aac3b83f7c2bfceb6807441fb0728a827731e982
MANIFEST = json.loads(r'''
[
 [
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.10.2 Вопросы 2.MOV",
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.10.2 Вопросы 2.mp4",
  540033959,
  540906305,
  639334575881352637
 ],
 [
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.10.3 Вопросы 3.MOV",
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.10.3 Вопросы 3.mp4",
  624478971,
  625551540,
  639334578371507525
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3512.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3512.mp4",
  89833289,
  89363536,
  639335197797028903
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3513.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3513.mp4",
  112891149,
  112287455,
  639335198212118010
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3514.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3514.mp4",
  87509809,
  86991240,
  639335198529972133
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3516.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3516.mp4",
  408772528,
  406705404,
  639335881888814334
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3517.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3517.mp4",
  272258541,
  270633632,
  639335883208727422
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3518.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3518.mp4",
  152231807,
  151569361,
  639335883994204321
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3519.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3519.mp4",
  76047145,
  75706761,
  639335884405910981
 ],
 [
  "Общая медицина/Чикуров 14.02.2023/IMG_3525.MOV",
  "Общая медицина/Чикуров 14.02.2023/IMG_3525.mp4",
  64804842,
  64500955,
  639335884731600152
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 1 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 1 часть.mp4",
  784436217,
  785831303,
  639334690176965707
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 2 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 2 часть.mp4",
  1049111711,
  1050895488,
  639334695495020350
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 3 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 3 часть.mp4",
  983715510,
  985728786,
  639334700040857014
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 4 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/27.09.2023 4 часть.mp4",
  569974309,
  570845500,
  639334702896678369
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 2 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 2 часть.mp4",
  708592983,
  710252343,
  639334710329956886
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 3 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 3 часть.mp4",
  1140138398,
  1142081869,
  639334715523029813
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/09.10.2023/2 часть .mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/09.10.2023/2 часть .mp4",
  1054865139,
  1056553461,
  639334720632945606
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 2 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 2 часть.mp4",
  708592983,
  710252343,
  639334728076856317
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 3 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 3 часть.mp4",
  1140138398,
  1142081869,
  639334733260577816
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/29.09.2023/29.09.2023 1 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/29.09.2023/29.09.2023 1 часть.mp4",
  1268649194,
  1270056237,
  639334739135680030
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/29.09.2023/29.09.2023 4 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/29.09.2023/29.09.2023 4 часть.mp4",
  417077354,
  418204972,
  639334741010502522
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Вертикальный размер окклюзии(VDO) в клинической практике .MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Вертикальный размер окклюзии(VDO) в клинической практике .mp4",
  1373406241,
  1376145848,
  639334746780428770
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Височно-нижнечелюстной сустав_ интегративная функциональная анатомия.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Височно-нижнечелюстной сустав_ интегративная функциональная анатомия.mp4",
  592584732,
  593983015,
  639334749222699943
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Основы междисциплинарного леч. Протоколы леч.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Основы междисциплинарного леч. Протоколы леч.mp4",
  945128220,
  947110634,
  639334753213044931
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Основы междисциплинарного лечения_ стоматолог, физиотерапевт, логопед.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Основы междисциплинарного лечения_ стоматолог, физиотерапевт, логопед.mp4",
  945128220,
  947110634,
  639334757187705609
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Протоколы КЛКТ. Часть 1.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Протоколы КЛКТ. Часть 1.mp4",
  1965197437,
  1966841581,
  639334765797567630
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Протоколы КЛКТ. Часть 2.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Протоколы КЛКТ. Часть 2.mp4",
  1344927492,
  1346557846,
  639334771458767496
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Рентгенологическое исследование шейного отдела.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Мариано Рокабадо/Рентгенологическое исследование шейного отдела_web.mp4",
  1993768133,
  1996478307,
  639334780587757930
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Миофункционалтная терапия/Миофункциональная ортодонтия вебинар ОХИС/Вредные привычки, аномалии прикуса и дисфункция дыхательных путей предотвратимые хронические проблемы.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Миофункционалтная терапия/Миофункциональная ортодонтия вебинар ОХИС/Вредные привычки, аномалии прикуса и дисфункция дыхательных путей предотвратимые хронические проблемы.mp4",
  1082345183,
  1083340297,
  639334785088756681
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 1.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 1.mp4",
  9700764983,
  9704602757,
  639334823051994248
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 10.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 10.mp4",
  6252768247,
  6255371712,
  639334847623508614
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 11.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 11.mp4",
  6490370495,
  6493678201,
  639334873487291610
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 13.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 13.mp4",
  4782905880,
  4785126948,
  639334892456266846
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 14.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 14.mp4",
  3573193553,
  3574554523,
  639334906839163984
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 16.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 16.mp4",
  4433564428,
  4435529158,
  639334923992241907
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 17.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 17.mp4",
  4965871036,
  4968271850,
  639334943710169160
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 18.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 18.mp4",
  4173337662,
  4174597020,
  639334960221668885
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 19.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 19.mp4",
  3864802268,
  3865712089,
  639334975211892405
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 2.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 2.mp4",
  11998055166,
  12002016681,
  639335021561446501
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 20.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 20.mp4",
  4150320986,
  4151600522,
  639335037997363447
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 5.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 5.mp4",
  5239309926,
  5241612350,
  639335090215288682
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 8.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 8.mp4",
  5383417960,
  5385880024,
  639335111582989131
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 9.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 9.mp4",
  1208787596,
  1209869133,
  639335116899975176
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/1.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/1.mp4",
  456193726,
  459985061,
  639336937660478427
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/2.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/2.mp4",
  710334215,
  716471532,
  639336942324103950
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/3.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/3.mp4",
  542635304,
  545287410,
  639336946182253591
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/4.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/4.mp4",
  305520677,
  308070854,
  639336948324358781
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/5,6.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/5,6.mp4",
  807590538,
  814008975,
  639336951605274045
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/7.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/7.mp4",
  872869850,
  879022996,
  639336956245553899
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/8.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 1. Глобальный подход/8.mp4",
  1322226203,
  1327534278,
  639336964810997111
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/10.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/10.mp4",
  1434747296,
  1437485482,
  639336974742488689
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/11.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/11.mp4",
  1502334112,
  1507233152,
  639336985278543010
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/12.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/12.mp4",
  511396975,
  512632837,
  639336989858867517
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/9.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 2. Дети/9.mp4",
  2202394497,
  2207694411,
  639337001852697301
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/13.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/13.mp4",
  3340810427,
  3347261841,
  639337023171951033
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/14.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/14.mp4",
  3214037943,
  3221224902,
  639337045841178204
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/15.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/15.mp4",
  3060502712,
  3065647335,
  639337067384586126
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/16.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 3. Подростки/16.mp4",
  3300757194,
  3306054668,
  639337089887186407
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/17.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/17.mp4",
  277358132,
  279922748,
  639337096796814272
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/18.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/18.mp4",
  1110491296,
  1115987627,
  639337102875189371
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/19.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/19.mp4",
  909342077,
  913505198,
  639337109608740579
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/20.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/20.mp4",
  985217502,
  991488804,
  639337116424978721
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/21.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/21.mp4",
  1005927472,
  1011622663,
  639337123500330067
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/22.mkv",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/OSB/Модуль 4. Взрослые/22.mp4",
  1069852906,
  1075945576,
  639337130896599427
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 1 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/Арагао/28.09.2023 1 часть.mp4",
  852025220,
  272723740,
  639340182301921267
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 1 часть.MOV",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Wilson Aragao RFA/ПРодвинутый курс РФА 2023/28.09.2023/28.09.2023 1 часть.mp4",
  852025220,
  272728712,
  639340190604074451
 ],
 [
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.5-7 Общие принципы построения проф леч и реабилит протоколов.MOV",
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.5-7 Общие принципы построения проф леч и реабилит протоколов.mp4",
  1013549619,
  225121493,
  639340198294360668
 ],
 [
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 3.mov",
  "Стоматология и миотерапия/Функциональная стоматология и ортодонтия/Орландо Сантьяго/Урок 3.mp4",
  7793961615,
  1097030588,
  639337772182632000
 ],
 [
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.4.0 Управляемая интервальная оксигенация.MOV",
  "Общая медицина/Митохондриальная медицина ИГГТ/Гипокситерапия/1.4.0 Управляемая интервальная оксигенация.mp4",
  640430791,
  179409241,
  639337891610331100
 ]
]
''' )

COLUMNS = {
 "knowledge_entries": ("id","relative_path","parent_path","name","entry_type","extension","media_kind","size_bytes","modified_at","hidden","indexed_at"),
 "knowledge_policies": ("relative_path","allow_download","updated_at","updated_by"),
 "knowledge_video_compat": ("entry_id","relative_path","source_size","source_mtime","status","requested_at","updated_at","last_accessed_at","codec_name","pix_fmt","output_size","error"),
}

def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def say(s):
    print(s, flush=True)

def sid(p):
    return hashlib.sha256(p.encode("utf-8")).hexdigest()[:32]

def mount_guard(source, address, interface):
    filesystems = json.loads(subprocess.check_output(
        ["findmnt", "-J", "-M", str(ROOT), "-o", "TARGET,SOURCE,FSTYPE,VFS-OPTIONS"],
        encoding="utf-8"))["filesystems"]
    require(isinstance(filesystems, list) and len(filesystems) == 1, "QNAP_MOUNT_GUARD")
    fs = filesystems[0]
    require(fs.get("target") == str(ROOT) and fs.get("source") == source
            and fs.get("fstype") == "cifs"
            and "ro" in fs.get("vfs-options", "").split(","), "QNAP_MOUNT_GUARD")
    route = subprocess.check_output(["ip", "-4", "route", "get", address], text=True)
    require(f"dev {interface} " in route, "VPN_ROUTE_GUARD")

def service_identity():
    pid = subprocess.check_output(["systemctl", "show", "az-baze-auth", "-p", "MainPID", "--value"], text=True).strip()
    require(pid.isdigit() and int(pid)>0, "NO_LIVE_SERVICE")
    proc = Path("/proc")/pid
    status = {line.split(":")[0]: line.split(":",1)[1].split()
              for line in (proc/"status").read_text().splitlines() if ":" in line}
    env = dict(item.split(b"=",1) for item in (proc/"environ").read_bytes().split(b"\0")
               if item.startswith((b"AZBAZE_DB=", b"AZBAZE_KNOWLEDGE_ROOT=")))
    require(Path(os.fsdecode(env.get(b"AZBAZE_DB", os.fsencode(DB)))).resolve()==DB,
            "DATABASE_PATH_GUARD")
    require(Path(os.fsdecode(env.get(b"AZBAZE_KNOWLEDGE_ROOT", os.fsencode(ROOT))))==ROOT,
            "ROOT_PATH_GUARD")
    return int(status["Uid"][1]), int(status["Gid"][1]), list(map(int,status["Groups"]))

@contextlib.contextmanager
def as_service(uid, gid, groups):
    old_groups, old_gid = os.getgroups(), os.getegid()
    os.setgroups(groups)
    os.setegid(gid)
    try:
        os.seteuid(uid)
        try:
            yield
        finally:
            os.seteuid(0)
    finally:
        os.setegid(old_gid)
        os.setgroups(old_groups)



def guard_mount():
    mount_guard("//192.168.0.233/обучение", "192.168.0.233", "az-qnap")

def manifest_guard():
    require(len(MANIFEST)==69, "MANIFEST_COUNT")
    require(sum(r[2] for r in MANIFEST)==138808643599 and sum(r[3] for r in MANIFEST)==129864093614, "MANIFEST_BYTES")
    paths = [p for r in MANIFEST for p in r[:2]]
    require(len(set(p.casefold() for p in paths))==138 and len({sid(p) for p in paths})==138, "MANIFEST_DUPLICATE")
    for old,new,src,size,ticks in MANIFEST:
        for p in (old,new):
            z=PurePosixPath(p)
            require(not z.is_absolute() and p==z.as_posix() and z.parts[0] in ("Стоматология и миотерапия","Общая медицина") and all(x not in (".","..") and not x.startswith(("._","@")) and x.casefold() not in ("оригиналы","зуботехническое обучение") for x in z.parts), "PATH_GUARD")
        require(PurePosixPath(old).parent==PurePosixPath(new).parent and PurePosixPath(old).suffix.lower() in (".mov",".mkv") and PurePosixPath(new).suffix==".mp4" and src>0 and size>0 and ticks>621355968000000000, "MANIFEST_ROW")

def check_ranges(path, size):
    # Same Werkzeug conditional range mechanism used by the installed Flask route.
    # This is intentionally not a live authenticated HTTP request.
    for start in (0,size-32):
        with contextlib.closing(EnvironBuilder(path="/", headers={"Range":f"bytes={start}-{start+31}"})) as builder:
            resp=send_file(path,builder.get_environ(),mimetype="video/mp4",
                           download_name=path.name,conditional=True,etag=True,max_age=0)
            try:
                require(resp.status_code==206 and resp.headers.get("Content-Range")==f"bytes {start}-{start+31}/{size}", "RANGE_RESPONSE")
                resp.direct_passthrough=False
                data=resp.get_data()
                require(len(data)==32, "RANGE_LENGTH")
                if start==0:
                    require(data[4:8]==b"ftyp", "MP4_FTYP")
            finally:
                resp.close()

def faststart(path,size):
    with path.open("rb") as f:
        pos=0
        saw_ftyp=saw_moov=False
        for _ in range(512):
            require(pos+8<=size,"MP4_HEADER")
            f.seek(pos)
            raw=f.read(8)
            require(len(raw)==8,"MP4_SHORT_HEADER")
            n,tag=struct.unpack(">I4s",raw)
            h=8
            if n==1:
                raw=f.read(8)
                require(len(raw)==8,"MP4_LARGE_HEADER")
                n=struct.unpack(">Q",raw)[0]
                h=16
            elif n==0:
                n=size-pos
            require(h<=n<=size-pos,"MP4_BOX_BOUNDS")
            if tag==b"ftyp": saw_ftyp=True
            if tag==b"moov": saw_moov=True
            if tag==b"mdat":
                require(saw_ftyp and saw_moov and n>h,"MP4_NOT_FASTSTART")
                return
            pos+=n
        raise RuntimeError("MP4_HEADER_LIMIT")

def media_preflight():
    meta={}
    for i,(old,new,src,size,ticks) in enumerate(MANIFEST,1):
        try:
            path=ROOT/new
            require(path.resolve(strict=True)==path, "MEDIA_SYMLINK")
            require(not os.path.lexists(ROOT/old),"OLD_ACTIVE_PATH_EXISTS")
            st=path.stat()
            expected=(ticks-621355968000000000)//10000000
            require(stat.S_ISREG(st.st_mode) and st.st_size==size and abs(int(st.st_mtime)-expected)<=1,"MEDIA_RECEIPT_MISMATCH")
            faststart(path,size)
            check_ranges(path,size)
            meta[new]=(size,str(int(st.st_mtime)))
        except Exception as exc:
            raise RuntimeError(f"MEDIA_PREFLIGHT_{i}: {new}: {exc}") from exc
        if i%10==0 or i==69: say(f"MEDIA_FASTSTART_RANGE={i}/69")
    return meta

def schema_guard(c):
    for table,cols in COLUMNS.items():
        require(tuple(r[1] for r in c.execute("PRAGMA table_info("+table+")"))==cols,"SCHEMA_GUARD="+table)
        require(not c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(table,)).fetchall(),"TRIGGER_GUARD="+table)
    # No unexpected dependents or foreign-key cascades from path/id changes.
    for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        q='"'+name.replace('"','""')+'"'
        for fk in c.execute("PRAGMA foreign_key_list("+q+")"):
            require(fk[2] not in COLUMNS and name not in COLUMNS,"FOREIGN_KEY_GUARD="+name)

def snapshot(c):
    # Compare exact rows, including all ACL policies and unrelated entries/states.
    return {t:[tuple(r) for r in c.execute("SELECT * FROM "+t+" ORDER BY "+cols[0])]
            for t,cols in COLUMNS.items()}

def build_plan(data,meta):
    ents={r[0]:r for r in data["knowledge_entries"]}
    bypath={r[1]:r for r in data["knowledge_entries"]}
    states={r[0]:r for r in data["knowledge_video_compat"]}
    policies={r[0] for r in data["knowledge_policies"]}
    affected={sid(p) for r in MANIFEST for p in r[:2]}
    changes=[]
    already=0
    now=datetime.datetime.now(ZoneInfo("Asia/Novosibirsk")).isoformat(timespec="seconds")
    utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
    def check_entry(row,p,sz):
        z=PurePosixPath(p)
        require(row is not None and row[0]==sid(p) and row[1]==p and row[2]==z.parent.as_posix() and row[3]==z.name and row[4]=="file" and row[5]==z.suffix.lower() and row[6]=="video" and row[7]==sz and row[9]==0,"CATALOG_ROW_MISMATCH="+p)
    for old,new,src,size,ticks in MANIFEST:
        o,n=sid(old),sid(new)
        a,b=bypath.get(old),bypath.get(new)
        require(ents.get(o)==a and ents.get(n)==b,"ID_COLLISION="+new)
        require(old not in policies and new not in policies,"AFFECTED_POLICY_EXISTS="+new)
        require((a is None)!=(b is None),"SOURCE_TARGET_COLLISION_OR_MISSING="+new)
        for k,p in ((o,old),(n,new)):
            s=states.get(k)
            if s:
                require(s[1]==p and s[4] in ("source_ok","evicted","error"),"ACTIVE_OR_CACHED_VIDEO_STATE="+p)
        for s in states.values():
            if s[1] in (old,new): require(s[0] in (o,n),"VIDEO_STATE_PATH_COLLISION="+new)
        length,mtime=meta[new]
        require(length==size,"METADATA_SIZE_GUARD")
        if b is not None:
            check_entry(b,new,size)
            require(b[8]==mtime and o not in states,"ALREADY_SYNCED_MISMATCH="+new)
            s=states.get(n)
            require(s is not None and tuple(s[1:5])==(new,size,mtime,"source_ok"),"ALREADY_SYNCED_STATE_MISMATCH="+new)
            already+=1
            continue
        check_entry(a,old,src)
        require(n not in states,"TARGET_STATE_EXISTS="+new)
        z=PurePosixPath(new)
        row=(n,new,a[2],z.name,a[4],".mp4",a[6],size,mtime,a[9],now)
        state=(n,new,size,mtime,"source_ok",utc,utc,None,"h264",None,None,None)
        changes.append((o,row,state))
    return changes,already,affected

def apply(c,meta,pre):
    c.execute("BEGIN IMMEDIATE")
    try:
        schema_guard(c)
        before=snapshot(c)
        changes,already,affected=build_plan(before,meta)
        require(changes_signature(before)==changes_signature(pre),"AFFECTED_ROWS_CHANGED_SINCE_BACKUP")
        for old,row,state in changes:
            c.execute("DELETE FROM knowledge_video_compat WHERE entry_id=?",(old,))
            cur=c.execute("UPDATE knowledge_entries SET id=?,relative_path=?,parent_path=?,name=?,entry_type=?,extension=?,media_kind=?,size_bytes=?,modified_at=?,hidden=?,indexed_at=? WHERE id=?",(*row,old))
            require(cur.rowcount==1,"UPDATE_COUNT")
            c.execute("INSERT INTO knowledge_video_compat VALUES("+",".join("?"*12)+")",state)
        after=snapshot(c)
        require(len(after["knowledge_entries"])==len(before["knowledge_entries"]),"CATALOG_COUNT_CHANGED")
        require(after["knowledge_policies"]==before["knowledge_policies"],"POLICIES_CHANGED")
        for t in ("knowledge_entries","knowledge_video_compat"):
            require([r for r in after[t] if r[0] not in affected]==[r for r in before[t] if r[0] not in affected],"UNRELATED_ROWS_CHANGED="+t)
        final_changes,final_count,_=build_plan(after,meta)
        require(not final_changes and final_count==69,"POSTCONDITION")
        guard_mount()
        c.commit()
        return len(changes),already
    except BaseException:
        c.rollback()
        raise

def changes_signature(data):
    ids={sid(p) for r in MANIFEST for p in r[:2]}
    return tuple(tuple(r for r in data[t] if r[0] in ids) for t in ("knowledge_entries","knowledge_video_compat"))

def ro(path):
    c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=10)
    c.execute("PRAGMA query_only=ON")
    return c

def main():
    require(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","HOST_GUARD")
    os.umask(0o077)
    manifest_guard()
    for name,expected in BLOBS.items():
        raw=(APP/name).read_bytes()
        blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        require(blob==expected,"RUNTIME_BLOB_MISMATCH="+name+":"+blob)
    guard_mount()
    uid,gid,groups=service_identity()
    with as_service(uid,gid,groups):
        with contextlib.closing(ro(DB)) as c:
            c.execute("BEGIN")
            schema_guard(c)
            pre=snapshot(c)
            # Fail on catalog/ACL conflicts before any media reads.
            provisional={r[1]:(r[3],str((r[4]-621355968000000000)//10000000)) for r in MANIFEST}
            # For an already synchronized row, use the stored actual mtime for early validation.
            actual={r[1]:r[8] for r in pre["knowledge_entries"]}
            for new in provisional:
                if new in actual and actual[new] is not None:
                    provisional[new]=(provisional[new][0],actual[new])
            build_plan(pre,provisional)
        say("CATALOG_SCOPE=69; QNAP_READ_ONLY; MEDIA_CHECK_START")
        meta=media_preflight()
    guard_mount()
    require(service_identity()==(uid,gid,groups),"SERVICE_IDENTITY_CHANGED")
    wal=Path(str(DB)+"-wal")
    need=2*(DB.stat().st_size+(wal.stat().st_size if wal.exists() else 0))+64*1024*1024
    require(shutil.disk_usage(DB.parent).free>need,"INSUFFICIENT_BACKUP_SPACE")
    backup=Path(tempfile.mkdtemp(prefix="knowledge-sync69-",dir=DB.parent))
    os.chown(backup,uid,gid)
    dest=backup/"auth-before-sync69.db"
    try:
        with as_service(uid,gid,groups):
            with contextlib.closing(ro(DB)) as src, contextlib.closing(sqlite3.connect(dest)) as dst:
                src.backup(dst)
                require(dst.execute("PRAGMA quick_check").fetchall()==[("ok",)],"BACKUP_CHECK_FAILED")
                schema_guard(dst)
                pre=snapshot(dst)
                build_plan(pre,meta)
            say("BACKUP="+str(dest))
            with contextlib.closing(sqlite3.connect(DB,timeout=10,isolation_level=None)) as c:
                c.execute("PRAGMA foreign_keys=ON")
                updated,already=apply(c,meta,pre)
        say(f"CATALOG_SYNC=PASS; UPDATED={updated}; ALREADY={already}; SOURCE_OK=69")
        say("MEDIA_FASTSTART=69/69; LOCAL_RANGE_206=69/69; LIVE_BROWSER_PLAYBACK=PENDING")
        say("QNAP_READ_ONLY; ORIGINALS_NOT_ACCESSED; POLICIES_UNCHANGED; CONVERSION=NONE; SERVICE_RESTART=NONE; UNRELATED_ROWS_UNCHANGED")
        for old,new,*_ in MANIFEST:
            if ("OSB/Модуль 1." in new and new.endswith("/1.mp4")) or ("Гипокситерапия/" in new and new.endswith("1.4.0 Управляемая интервальная оксигенация.mp4")):
                say("PLAYBACK_SAMPLE=https://az-baze.ru/knowledge-view/"+sid(new))
    finally:
        for p in backup.iterdir():
            if p.is_file(): os.chown(p,0,0); os.chmod(p,0o600)
        os.chown(backup,0,0); os.chmod(backup,0o700)

if __name__=="__main__":
    main()
