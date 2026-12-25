"""`npx skills add` refuses a skill whose front matter is not strict YAML: a description with `word: word` needs quotes."""

import json
from pathlib import Path

SKILL = Path(__file__).parents[1] / "skills/hf-blender/SKILL.md"


def test_front_matter_is_yaml_that_installers_read():
    _, front, _ = SKILL.read_text().split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
    assert fields["name"] == SKILL.parent.name
    description = json.loads(fields["description"])  # in double quotes, so that a colon inside is only text
    assert 0 < len(description) <= 1024
