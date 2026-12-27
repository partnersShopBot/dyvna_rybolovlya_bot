#!/usr/bin/env python3
"""Какие рыбы есть у авторов, которые выкладывают свои снимки как CC0. Наружу — названия файлов и числа."""
import re, collections
import harvest_fn as H
RX = re.compile(r"cejn|candát|okoun|štika|sumec|kapr|plotice|lín |lín\.|bolen|jelec|perlín|úhoř|mník|parma|podoustev|lipan|ježdík|ouklej|karas|pstruh|siven|amur|tolstolob|hrouzek|ostroretka|piskoř|střevle|hořavka|losos|jeseter|slunečnice|ryba|ryby|fish|esox|perca|sander|silurus|cyprinus|abramis|rutilus|carassius|tinca", re.I)
for u in ("Pohled 111", "Jiří Zelenka"):
    T = []; c = {}
    for _ in range(60):
        d = H.api(action="query", list="allimages", aiuser=u, aisort="timestamp", ailimit="500", **c); T += [x["title"] for x in d.get("query", {}).get("allimages", [])]; c = d.get("continue") or {}
        if not c: break
    F = [t for t in T if RX.search(t)]; print("АВТОР", u, "файлов", len(T), "о рыбах", len(F))
    I = H.info(F); C = collections.Counter(re.sub(r"\s*\(.*|\s*\d+.*|\.jpe?g.*", "", m["title"][5:], flags=re.I).strip() for m in I); print("  ", dict(C.most_common(60)))
    for m in I:
        if re.search(r"candát|sumec|bolen|parma|podoustev|losos|úhoř|cejn|štika|piskoř", m["title"], re.I): print("  ФАЙЛ", m["title"][5:90], "|", m["w"], "x", m["h"], "|", m["lic"], "|", m["desc"][:80].replace("\n", " "))
