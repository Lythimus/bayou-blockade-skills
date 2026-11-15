#!/usr/bin/env python3
"""Compare the visible text of an old hand-written page with its rebuilt version.

    python3 textdiff.py old-page.html dist/campaigns/<slug>/index.html

Prints a unified diff of sentences. Use it when porting a page into the template:
anything beyond the added status box and site chrome is a wording change a person
has to approve.
"""
import difflib
import re
import sys
from html.parser import HTMLParser


class Text(HTMLParser):
    SKIP = {"script", "style", "head", "nav", "header", "footer", "textarea"}

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.chunks.append(data)


def sentences(path):
    p = Text()
    p.feed(open(path, encoding="utf-8").read())
    text = re.sub(r"\s+", " ", " ".join(p.chunks)).strip()
    return [s.strip() for s in re.split(r"(?<=[.!?\"”])\s+", text) if s.strip()]


old, new = sentences(sys.argv[1]), sentences(sys.argv[2])
diff = list(difflib.unified_diff(old, new, "old", "new", lineterm="", n=0))
print("\n".join(diff) if diff else "no wording differences")
