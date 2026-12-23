"""Bad payloads must be rejected before a heuristic or schedule uses them."""
import json
from pathlib import Path

import pytest

from ai_media_agent.cli import main


@pytest.mark.parametrize("command,payload", [
    (["script"], {"beats":[{"kind":"hook", "spoken":123}]}),
    (["script"], {"beats":[{"kind":"hook","spoken":"Hi","pause":"nan"}]}),
    (["script"], {"beats":[{"kind":"hook","spoken":"Hi"}],"rate":True}),
    (["script"], {"beats":[{"kind":"hook","spoken":"Hi"}],"claims":[None]}),
    (["seo"], {"title":"Bếp nhỏ","description":"Một căn bếp","tags":"bếp"}),
    (["seo"], {"title":"Bếp nhỏ","description":"Một căn bếp","queries":[42]}),
    (["comments","--replies"], [{"reply":""}]),
    (["comments","--replies"], ["bad"]),
    (["comments","--replies"], []),
    (["plan","check"], {"capacity_hours":4,"items":[{"id":["x"]}]}),
    (["plan","check"], {"capacity_hours":4,"items":[{"id":"x","day":"2026-12-01","tasks":"edit"}]}),
    (["audit"], {"titles":"not an array"}),
    (["audit"], {"have":{"titles":-1}}),
    (["audit"], {"findings":[{"id":"score","confidence":1,"effort":1,"impact":True,"evidence":"x"}]}),
])
def test_shr17_wrong_shape_is_actionable(write, capsys, command, payload):
    path = write("dữ liệu.json", payload)
    code = main([*command, str(path)])
    result = json.loads(capsys.readouterr().out)
    assert code == 1 and result["errors"] and result["errors"][0]["code"] != "internal"


@pytest.mark.parametrize("args", [
    ["shorts","--count","0","examples/tea.srt"],
    ["viral","examples/videos.json","--top","-1"],
    ["viral","examples/videos.json","--min-age-days","-1"],
    ["package","--title","My first table","--thumbnail","Done","--max-thumb-words","0"],
    ["chapters","--validate","--duration","nan","examples/tea.srt"],
])
def test_shr17_numeric_settings_are_validated(args, capsys):
    args = [str(Path(__file__).resolve().parents[1] / x) if x.startswith("examples/") else x for x in args]
    code = main(args)
    result = json.loads(capsys.readouterr().out)
    assert code == 1 and result["errors"][0]["code"] in ("invalid_setting","invalid_duration")


def test_shr01_seo_readiness_reflects_approved_restrictions(write, capsys):
    path = write("title.json", {"title":"Grow basil", "description":"Grow basil at home", "tags":["magic"]})
    assert main(["seo",str(path),"--avoid","magic"]) == 1
    assert not json.loads(capsys.readouterr().out)["data"]["ready"]
