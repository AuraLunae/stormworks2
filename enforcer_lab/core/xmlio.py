"""Reads vehicle files without damaging the scripts inside: the game keeps raw line breaks in attributes, ordinary XML readers turn them into spaces."""
import re
import xml.etree.ElementTree as ET

_VALUE = re.compile(r"=\s*(\"[^\"]*\"|'[^']*')")


def load(path):
    text = open(path, encoding="utf-8", newline="").read()
    keep = lambda m: m[0].replace("\r\n", "\n").replace("\r", "\n").replace("\n", "&#10;").replace("\t", "&#9;")
    return ET.fromstring(_VALUE.sub(keep, text).encode("utf-8"))


def scripts(root): return sorted(o.get("script") for o in root.iter("object") if o.get("script"))
