import json

from src.mcp.flavor_graph import read_flavor_graph


def _mise(tmp_path):
    (tmp_path / "data/derived").mkdir(parents=True)
    (tmp_path / "public").mkdir()
    (tmp_path / "data/derived/mise_936_ingredients.json").write_text(
        json.dumps(
            [
                {"id": 1, "name": "Tea", "molecules": ["1"]},
                {"id": 2, "name": "Green tea", "molecules": []},
            ]
        )
    )
    (tmp_path / "public/key_odorants.json").write_text(
        json.dumps({"ingredients": {"Cream": {"confidence": "low"}}})
    )
    return tmp_path


def test_lookup_prefers_exact(monkeypatch, tmp_path):
    monkeypatch.setenv("MISE_PATH", str(_mise(tmp_path)))
    out = read_flavor_graph("ingredients", "tea")
    assert [m["id"] for m in out["matches"]] == [1]


def test_partial_list_and_key_odorants(monkeypatch, tmp_path):
    monkeypatch.setenv("MISE_PATH", str(_mise(tmp_path)))
    assert read_flavor_graph("ingredients")["names"] == ["Green tea", "Tea"]
    assert read_flavor_graph("key_odorants", "cream")["matches"] == [{"confidence": "low"}]
    assert "Sorry" in read_flavor_graph("ingredients", "zzz")["message"]


def test_missing_data_apologises(monkeypatch, tmp_path):
    monkeypatch.setenv("MISE_PATH", str(tmp_path / "nope"))
    assert "Sorry" in read_flavor_graph()["error"]


def test_bad_json_and_bad_dataset(monkeypatch, tmp_path):
    root = _mise(tmp_path)
    (root / "data/derived/mise_936_ingredients.json").write_text("{not json")
    monkeypatch.setenv("MISE_PATH", str(root))
    assert "Sorry" in read_flavor_graph("ingredients", "tea")["error"]
    assert "Sorry" in read_flavor_graph("nope")["error"]
