"""Matched ordinary/guided requests using the offline provider and the same search settings."""
import asyncio
import json
import sys
from pathlib import Path

from replay import HERE, run
from app.core.config import Settings
from app.schemas.layout_strategy import LayoutStrategy
from app.schemas.requirements import RequirementsInput
from app.services.vastu_recommendations import recommend, guided_requirements


async def main(output):
    corpus = json.loads((HERE / "cases.json").read_text())
    settings = Settings(_env_file=None, llm_provider="rules", openai_api_key=None)
    rows = []
    for name in ("15x30-north", "20x40-south", "30x40-east"):
        case = next(c for c in corpus["cases"] if c["id"] == name)
        req = RequirementsInput.model_validate(case["input"])
        rec = await recommend(req, settings, "rules")
        guided = guided_requirements(req, LayoutStrategy.model_validate(rec["strategy"]))
        row = {"id": name, "provider": rec["provider"], "fallback": rec["fallback"], "strategy": rec["strategy"]}
        for key, inp in (("ordinary", req), ("guided", guided)):
            out = run({"input": inp.model_dump()}, corpus["timeout_seconds"])
            lead = next(iter(out.get("options", [])), None)
            row[key] = {k: lead[k] for k in ("score", "violations", "functional", "valid", "anchors")} if lead else out
        rows.append(row)
    Path(output).write_text(json.dumps(rows, indent=2), encoding="utf-8")

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
