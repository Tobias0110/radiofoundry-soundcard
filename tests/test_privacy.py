"""Nothing private in the repository. A radio's address is its owner's DMR ID"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = {"12.152.116.66", "13.152.116.66", "12.255.255.254"}     # from the RadioFoundry manual


def texts():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in (".git", "dist", "build", "__pycache__", ".pytest_cache")]
        for f in files:
            with open(os.path.join(d, f), errors="replace") as h:
                yield os.path.relpath(os.path.join(d, f), ROOT), h.read()


def test_no_radio_address_or_home_path():
    bad = []
    for name, text in texts():
        bad += [(name, a) for a in re.findall(r"\b1[23]\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text) if a not in EXAMPLES]
        bad += [(name, a) for a in re.findall(r"/home/\w+", text) if a != "/home/ubuntu"]     # in a container
    assert not bad


def test_links_between_pages():
    for name, text in texts():
        if name.endswith(".md"):
            for link in re.findall(r"\]\((?!http)([^)#]+)", text):
                assert os.path.exists(os.path.join(ROOT, os.path.dirname(name), link)), (name, link)
