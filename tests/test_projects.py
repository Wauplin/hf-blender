"""PROJECT.md: what the next agent reads first."""

from types import SimpleNamespace

from hf_blender import projects


def test_the_page_lists_the_assets_and_songs(monkeypatch):
    records = {
        "p/assets/lamp/asset.json": {
            "take": 2,
            "takes": [{"take": 1, "from": "lamp.jpg"}, {"take": 2, "from": "a red\nlamp"}],
            "motion": {"clips": [{"name": "walk"}, {"name": "hop"}, "odd"]},
        },
        "p/assets/odd/asset.json": {"takes": "none", "motion": [], "take": None},
        "p/audio/monday/song.json": {"take": 1, "takes": [{"take": 1, "facts": {"seconds": 31.6, "bpm": 116.0}}]},
    }
    folders = {"p/assets": ["lamp", "odd", "broken"], "p/audio": ["monday"]}
    pages = {"p/PROJECT.md": b"# p\n\nintro\n\n## Notes\nmine\n"}
    fake = SimpleNamespace(read=pages.get, upload=pages.update, folders=folders.get, read_json=records.get)
    monkeypatch.setattr(projects, "list_runs", lambda *_, **__: [])
    for _ in range(2):  # written again from itself: nothing is there twice
        projects.update_project_page(fake, "p")
    page = pages["p/PROJECT.md"].decode()
    assert page.count("## Assets and songs") == 1 and page.startswith("# p\n\nintro\n\n## Assets") and "mine" in page
    assert "- `assets/lamp/lamp.glb`: take 2 of 2, from a red lamp, moves: walk, hop\n" in page
    assert "- `assets/odd/odd.glb`\n" in page and "broken" not in page
    assert "- `audio/monday/song.flac`: 32 s, 116 bpm\n" in page
