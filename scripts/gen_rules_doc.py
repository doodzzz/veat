#!/usr/bin/env python3
"""Render the rule catalogue as Markdown (docs/RULES.md).  Run by scripts/build-release.sh."""

from veat.analysis import refdata, rules, settings

TRACKS = {"vcf": "VCF 9.1 readiness", "compat": "Compatibility with the target vSphere release", "health": "Estate health"}


def main() -> None:
    cat = rules.build(settings.defaults())
    pack = refdata.load()
    print("# VEAT rule catalogue\n")
    print(f"{len(cat)} checks, generated from `backend/veat/analysis/rules.py` with default project settings "
          f"(target vSphere {settings.defaults()['target_version']}, reference pack {pack['version']}). "
          "Thresholds in titles and descriptions follow the project settings.\n")
    print("A rule can belong to more than one track; it is listed under the first that applies.\n")
    seen: set[str] = set()
    for track, title in TRACKS.items():
        rows = [r for r in cat if track in r.tracks and r.id not in seen]
        seen.update(r.id for r in rows)
        print(f"## {title} ({len(rows)})\n")
        head = "| Rule | Check | Area | " + ("Impact" if track == "vcf" else "Severity") + " | Why it matters | Recommendation |"
        print(head)
        print("|---|---|---|---|---|---|")
        for r in rows:
            level = r.readiness if track == "vcf" else r.severity
            print(f"| `{r.id}` | {r.title} | {r.category} | {level} | {r.description} | {r.recommendation} |")
        print()


if __name__ == "__main__":
    main()
