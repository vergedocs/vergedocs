"""Refresh the static Trust Center inventory from the checked-in Airgap SBOM."""

import json
from collections import Counter
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SBOM = ROOT / "enterprise/sbom/vergedocs-airgap-sbom.cdx.json"
PAGE = ROOT / "site/security/index.html"

LABELS = {
    "all": "All Components",
    "core": "VergeDocs Core",
    "stdlib": "Python & Stdlib",
    "pypi": "Third-Party PyPI",
    "adapter": "Optional Adapters",
}


def category(component: dict) -> str:
    name = component["name"]
    if name.startswith("vergedocs-airgap/"):
        return "core"
    if name == "python" or name.startswith("python-stdlib:"):
        return "stdlib"
    if component["purl"].startswith("pkg:pypi/"):
        return "pypi"
    if component["scope"] == "optional":
        return "adapter"
    raise ValueError(f"Unclassified SBOM component {name!r}")


def render_page(page: str, bom: dict) -> str:
    components = bom["components"]
    total = len(components)
    counts = Counter(all=total)
    rows = []
    for component in components:
        group = category(component)
        counts[group] += 1
        hashes = {h["alg"]: h["content"] for h in component.get("hashes", [])}
        if "SHA-256" in hashes:
            detail = f'<td class="vd-hash-mono">{escape(hashes["SHA-256"])}</td>'
        else:
            detail = f'<td>{escape(component["description"])}</td>'
        rows.append(
            f'              <tr data-sbom-cat="{group}"><td><code>{escape(component["name"])}</code></td>'
            f'<td>{escape(LABELS[group])}</td><td>{escape(component["type"])}</td>'
            f'<td>{escape(component["version"])}</td>{detail}</tr>'
        )

    buttons = []
    for group, label in LABELS.items():
        active = " is-active" if group == "all" else ""
        buttons.append(
            f'          <button type="button" class="vd-filter-btn{active}" data-sbom-filter="{group}">'
            f'{escape(label)} ({counts[group]})</button>'
        )

    crypto = next(c for c in components if c["name"] == "cryptography")
    requirement = next(
        p["value"] for p in crypto["properties"] if p["name"] == "vergedocs:requirement_spec"
    )
    spec = escape(bom["specVersion"])
    product = escape(bom["metadata"]["component"]["purl"])
    blocks = {
        "hero": f"{total}-component CycloneDX {spec} SBOM",
        "diagram": f"CDX {spec} SBOM ({total})",
        "summary": f"""
            <span class="vd-sec-kpi-label">CycloneDX {spec} SBOM</span>
            <strong class="vd-sec-kpi-val">{total} Components</strong>
            <span class="vd-sec-kpi-sub">{counts["core"]} core modules · {counts["adapter"]} optional adapters</span>
            """,
        "intro": f"""
          <h2 class="vd-h2">CycloneDX {spec} SBOM Component Breakdown ({total} Components)</h2>
          <p class="vd-lead">
            This inventory comes from <code>{SBOM.relative_to(ROOT).as_posix()}</code> for <code>{product}</code>.
            The requirement <code>{escape(requirement)}</code> sets a minimum version. The installed version depends on the image build.
          </p>
          """,
        "filters": "\n" + "\n".join(buttons) + "\n          ",
        "rows": "\n" + "\n".join(rows) + "\n              ",
    }
    for key, content in blocks.items():
        start, end = f"<!-- sbom:{key} -->", f"<!-- /sbom:{key} -->"
        before, rest = page.split(start)
        _, after = rest.split(end)
        page = before + start + content + end + after
    return page


if __name__ == "__main__":
    bom = json.loads(SBOM.read_text(encoding="utf-8"))
    PAGE.write_text(render_page(PAGE.read_text(encoding="utf-8"), bom), encoding="utf-8")
