import html
import shutil
from dataclasses import dataclass
from pathlib import Path

from devdriver import jsonv
from devdriver.shell import git, run

BRANCH = "evidence"


@dataclass(frozen=True)
class Site:
    repo: Path
    tree: Path
    slug: str

    @property
    def owner(self) -> str:
        return self.slug.split("/")[0]

    @property
    def name(self) -> str:
        return self.slug.split("/")[1]

    def raw_url(self, path: str) -> str:
        return f"https://raw.githubusercontent.com/{self.slug}/{BRANCH}/{path}"

    def page_url(self, path: str) -> str:
        return f"https://{self.owner}.github.io/{self.name}/{path}"

    def blob_url(self, path: str) -> str:
        return f"https://github.com/{self.slug}/blob/{BRANCH}/{path}"


def open_site(repo: Path, tree: Path, slug: str) -> Site:
    if not (tree / ".git").exists():
        git(["fetch", "origin", BRANCH], repo)
        git(["worktree", "add", "--force", str(tree), f"origin/{BRANCH}", "--detach"], repo)
    return Site(repo, tree, slug)


def sync(site: Site) -> None:
    git(["fetch", "origin", BRANCH], site.tree)
    git(["checkout", "--detach", f"origin/{BRANCH}"], site.tree)
    git(["reset", "--hard", f"origin/{BRANCH}"], site.tree)


def push(site: Site, message: str) -> None:
    git(["add", "-A"], site.tree)
    if not git(["status", "--porcelain"], site.tree):
        return
    git(["commit", "-m", message], site.tree)
    for _ in range(3):
        if run(["git", "push", "origin", f"HEAD:{BRANCH}"], site.tree, check=False).code == 0:
            return
        git(["fetch", "origin", BRANCH], site.tree)
        git(["rebase", f"origin/{BRANCH}"], site.tree)
    git(["push", "origin", f"HEAD:{BRANCH}"], site.tree)


def publish_evidence(site: Site, source: Path, sha: str) -> list[str]:
    sync(site)
    target = site.tree / "sha" / sha
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    push(site, f"Evidence for {sha[:12]}")
    return sorted(str(p.relative_to(target)) for p in target.rglob("*") if p.is_file())


def publish_dir(site: Site, source: Path, dest: str, message: str) -> None:
    sync(site)
    target = site.tree / dest
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    push(site, message)


def publish_file(site: Site, content: str, dest: str, message: str) -> None:
    sync(site)
    target = site.tree / dest
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    push(site, message)


def manifest_items(manifest: jsonv.JSON) -> list[dict[str, jsonv.JSON]]:
    try:
        return [jsonv.obj(item) for item in jsonv.arr(jsonv.obj(manifest).get("items"))]
    except TypeError:
        return []


def evidence_markdown(site: Site, sha: str, manifest: jsonv.JSON) -> str:
    lines = [f"Published at [`sha/{sha[:12]}`]({site.blob_url(f'sha/{sha}')})."]
    for item in manifest_items(manifest):
        path = jsonv.text(item.get("path")) if isinstance(item.get("path"), str) else ""
        kind = jsonv.text(item.get("kind")) if isinstance(item.get("kind"), str) else ""
        note = jsonv.text(item.get("note")) if isinstance(item.get("note"), str) else ""
        viewport = item.get("viewport")
        label = " ".join(
            x for x in (kind, viewport if isinstance(viewport, str) else "", note) if x
        )
        url = site.raw_url(f"sha/{sha}/{path}")
        if kind == "screenshot":
            lines.append(f'\n**{label}**\n\n<img src="{url}" width="420">')
        else:
            lines.append(f"- [{label or path}]({site.blob_url(f'sha/{sha}/{path}')})")
    return "\n".join(lines)


@dataclass(frozen=True)
class Shot:
    pr: int
    title: str
    sha: str
    path: str
    label: str


def gallery_html(day: str, shots: list[Shot]) -> str:
    cards = "\n".join(
        f'<figure><a href="../sha/{s.sha}/{html.escape(s.path)}">'
        f'<img loading="lazy" src="../sha/{s.sha}/{html.escape(s.path)}" '
        f'alt="{html.escape(s.label)}"></a>'
        f"<figcaption>#{s.pr} {html.escape(s.title)}<br><small>{html.escape(s.label)}"
        "</small></figcaption></figure>"
        for s in shots
    )
    empty = "<p>No screenshots were merged today.</p>" if not shots else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DeviceDesk gallery {day}</title>
<style>
body{{margin:0;padding:16px;font-family:system-ui,sans-serif;background:#faf7f0;color:#3a3631}}
h1{{font-size:20px;font-weight:600}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}}
figure{{margin:0;background:#fff;border:1px solid #e3ddd0;border-radius:8px;padding:8px}}
img{{width:100%;height:auto;border-radius:4px}}
figcaption{{font-size:13px;margin-top:6px}}
</style></head>
<body><h1>DeviceDesk gallery, {day}</h1>
<p>Screenshots from every pull request merged on {day} (Asia/Dhaka). Dislike something?
Add it to <code>corrections.md</code> via the daily needs-human issue.</p>
{empty}<main>
{cards}
</main></body></html>
"""
