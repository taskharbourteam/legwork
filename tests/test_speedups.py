"""Tests for speed-up utilities in discovery and analysis."""

import os

import pytest

from groundwork import discovery
from groundwork.analysis import select_evidence
from groundwork.discovery import language_required

from conftest import make_evidence, make_posting

class FakeProc:
    def __init__(self, args):
        self.args = args
        self.terminated = False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

def test_stay_awake_holds_sleep_only_during_the_block(monkeypatch):
    monkeypatch.setattr(discovery.sys, "platform", "darwin")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: "/usr/bin/caffeinate")

    procs = []
    def fake_popen(*args, **kwargs):
        procs.append(FakeProc(args[0]))
        return procs[-1]
    monkeypatch.setattr(discovery.subprocess, "Popen", fake_popen)

    with discovery.stay_awake():
        assert len(procs) == 1
        assert procs[0].args[:3] == ["caffeinate", "-i", "-w"]
        assert procs[0].args[-1] == str(os.getpid())
        assert not procs[0].terminated
    assert procs[0].terminated

def test_stay_awake_does_nothing_off_mac(monkeypatch):
    monkeypatch.setattr(discovery.sys, "platform", "linux")

    def fail_popen(*args, **kwargs):
        pytest.fail("Popen should not be called on Linux")
    monkeypatch.setattr(discovery.subprocess, "Popen", fail_popen)

    with discovery.stay_awake():
        pass

def test_language_required_reads_the_posting():
    ev = make_evidence()
    assert language_required("Requirements:\nBilingual (English and French) is required.", ev) == "Posting requires French"
    assert language_required("Must be fluent in French.", ev) == "Posting requires French"
    assert language_required("French is an asset.", ev) == ""
    assert language_required("French is required for positions in Quebec.", ev) == ""
    assert language_required("Bilingualism preferred", ev) == ""
    assert language_required("We must be fluent in our product.", ev) == ""
    assert language_required("", ev) == ""
    assert language_required("- Bilingualism in French and English.", ev) == "Posting requires French"
    assert language_required("Fully bilingual in English and French (written and verbal).", ev) == "Posting requires French"
    assert language_required("Excellent verbal and written communication skills in both French and English;", ev) == "Posting requires French"
    assert language_required("We welcome any second language (French, Mandarin, Cantonese)", ev) == ""
    assert language_required("English and French an asset.", ev) == ""
    ev.never_claim = []
    assert language_required("Must be fluent in French.", ev) == ""


def test_select_evidence_keeps_anchors_and_relevant_lines():
    catalog = [
        ("role-a", "Team Lead at Acme (2020 - 2024)"),
        ("cred-x", "BA, Psychology"),
        ("award-y", "Award: President's Award"),
    ] + [(f"b-{n}", f"Planted {n} rows of garden vegetables") for n in range(36)] + [
        ("b-zen", "Rolled out Zendesk macros and coaching to 40 agents"),
    ]
    posting = make_posting()
    out = select_evidence(catalog, posting, limit=12)
    assert len(out) == 13  # 3 anchors are always kept, plus at least 10 scored lines
    ids = [i for i, _ in out]
    assert "role-a" in ids
    assert "cred-x" in ids
    assert "award-y" in ids
    assert "b-zen" in ids
    assert ids == [i for i, _ in catalog if i in set(ids)]
    assert select_evidence(catalog[:5], posting, limit=12) == catalog[:5]
