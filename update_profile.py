#!/usr/bin/env python3
"""Update the generated activity section in README.md using GitHub's public API."""
from __future__ import annotations

import datetime as dt
import json
import html
from collections import Counter
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

START = "<!-- ACTIVITY:START -->"
END = "<!-- ACTIVITY:END -->"
UPDATED_PREFIX = "<!-- UPDATED:"
SELECTED_START = "<!-- SELECTED:START -->"
SELECTED_END = "<!-- SELECTED:END -->"
README = Path(__file__).with_name("README.md")
DAYS = 60
MAX_COMMITS = 100
MAX_PRS = 100


class GitHubError(RuntimeError):
    pass


class GitHub:
    def __init__(self, token: str | None = None):
        self.token = token

    def get(self, path: str, query: dict[str, str | int] | None = None):
        url = "https://api.github.com" + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-readme-updater"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            # A repository without a release is normal, unlike other API failures.
            if exc.code == 404 and path.endswith("/releases/latest"):
                return None
            raise GitHubError(f"GitHub API request failed ({exc.code}): {path}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise GitHubError(f"GitHub API request failed: {path}") from exc

    def all_pages(self, path: str, query: dict[str, str | int], limit: int = 1000):
        result = []
        for page in range(1, 11):
            data = self.get(path, {**query, "page": page, "per_page": 100})
            if not isinstance(data, list):
                raise GitHubError(f"Unexpected GitHub response: {path}")
            result.extend(data)
            if len(data) < 100 or len(result) >= limit:
                return result[:limit]
        return result[:limit]


def iso_date(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def owner_from_environment() -> str:
    return os.environ.get("GITHUB_REPOSITORY", "Rson9/profile").split("/", 1)[0] or "Rson9"


def collect_selected(api: GitHub, owner: str, limit: int = 4):
    query = f"author:{owner} is:pr is:merged is:public -user:{owner}"
    response = api.get("/search/issues", {"q": query, "page": 1, "per_page": MAX_PRS, "sort": "updated", "order": "desc"})
    if not isinstance(response, dict) or not isinstance(response.get("items"), list):
        raise GitHubError("Unexpected GitHub search response")
    counts = Counter()
    for item in response["items"][:MAX_PRS]:
        repo = item.get("repository_url", "").removeprefix("https://api.github.com/repos/")
        if repo:
            counts[repo] += 1
    projects = []
    for full_name, count in counts.items():
        details = api.get(f"/repos/{full_name}")
        if not isinstance(details, dict) or details.get("private") or details.get("fork"):
            continue
        projects.append({"name": full_name, "stars": details.get("stargazers_count", 0), "prs": count,
                         "description": details.get("description") or ""})
    return sorted(projects, key=lambda p: (p["stars"], p["prs"]), reverse=True)[:limit]


def collect(api: GitHub, owner: str, now: dt.datetime):
    since = now - dt.timedelta(days=DAYS)
    repos = api.all_pages(f"/users/{urllib.parse.quote(owner)}/repos", {"type": "owner", "sort": "updated"})
    # Include forks, but never expose private repositories.
    repos = [r for r in repos if r.get("owner", {}).get("login", "").lower() == owner.lower()
             and r.get("visibility", "public") == "public" and not r.get("private", False)]
    commits = []
    releases = []
    for repo in repos:
        name = repo["name"]
        full_name = repo["full_name"]
        if name.lower() == owner.lower() or repo.get("size") == 0:
            continue
        query = {"since": since.isoformat()}
        if repo.get("fork"):
            query["author"] = owner
        for commit in api.all_pages(f"/repos/{full_name}/commits", query, limit=MAX_COMMITS):
            if repo.get("fork") and (commit.get("author") or {}).get("login", "").lower() != owner.lower():
                continue
            commits.append({"repo": name, "sha": commit.get("sha", "")[:7],
                            "message": (commit.get("commit", {}).get("message", "").splitlines() or [""])[0],
                            "date": commit.get("commit", {}).get("author", {}).get("date", ""),
                            "url": commit.get("html_url", "")})
        release = api.get(f"/repos/{full_name}/releases/latest")
        if (release and release.get("published_at") and iso_date(release["published_at"]) >= since
                and (not repo.get("fork") or (release.get("author") or {}).get("login", "").lower() == owner.lower())):
            releases.append({"repo": name, "name": release.get("name") or release.get("tag_name", "release"),
                             "date": release["published_at"], "url": release.get("html_url", "")})
    commits.sort(key=lambda x: x["date"], reverse=True)
    prs = []
    query = f"author:{owner} is:pr is:merged is:public -user:{owner} merged:>={since.strftime('%Y-%m-%d')}"
    for page in range(1, 2):  # GitHub search is explicitly capped at 100 results for this updater.
        response = api.get("/search/issues", {"q": query, "page": page, "per_page": MAX_PRS, "sort": "updated", "order": "desc"})
        if not isinstance(response, dict) or not isinstance(response.get("items"), list):
            raise GitHubError("Unexpected GitHub search response")
        if response.get("incomplete_results"):
            raise GitHubError("GitHub search returned incomplete results")
        for item in response["items"][:MAX_PRS]:
            merged = item.get("closed_at") or ""
            if merged and iso_date(merged) >= since:
                repo_name = item.get("repository_url", "").rsplit("/", 2)[-2:]
                prs.append({"title": item.get("title", "untitled"), "repo": "/".join(repo_name),
                            "date": merged, "url": item.get("html_url", "")})
    prs.sort(key=lambda x: x["date"], reverse=True)
    return commits, releases, prs


def link(text: str, url: str) -> str:
    text = html.escape(text).replace("[", "&#91;").replace("]", "&#93;").replace("|", "&#124;").replace("\n", " ")
    url = url.replace("(", "%28").replace(")", "%29")
    return f"[{text}]({url})" if url else text


def render_selected(projects) -> str:
    lines = ["### Selected Projects", "", "Open-source projects I've contributed to, ranked by stars.", ""]
    if not projects:
        lines.append("_No selected projects yet._")
        return "\n".join(lines)
    lines.extend(["| Project | Stars | Contribution |", "| :--- | ---: | :--- |"])
    for project in projects:
        stars = f"{project['stars']:,}"
        label = "merged PR" if project["prs"] == 1 else "merged PRs"
        lines.append(f"| {link(project['name'], 'https://github.com/' + project['name'])} | {stars} | {project['prs']} {label} |")
    return "\n".join(lines)


def render(commits, releases, prs, updated: dt.datetime) -> str:
    owner = owner_from_environment()
    entries = {}
    counts = Counter(c['repo'] for c in commits)
    for commit in commits:
        name = commit['repo']
        count = counts[name]
        label = f"{count}+" if count >= MAX_COMMITS else str(count)
        if name not in entries:
            entries[name] = (commit['date'], link(name, f'https://github.com/{owner}/{name}'), f"{label} {'commit' if count == 1 else 'commits'}", "—")
    for release in releases:
        name = release['repo']
        date, project, activity, _ = entries.get(name, (release['date'], link(name, f'https://github.com/{owner}/{name}'), 'Release published', '—'))
        entries[name] = (max(date, release['date']), project, activity, link(release['name'], release['url']))
    pr_counts = Counter(p['repo'] for p in prs)
    for pr in prs:
        name = pr['repo']
        if name not in entries:
            count = pr_counts[name]
            entries[name] = (pr['date'], link(name, f'https://github.com/{name}'), f"{count} merged {'PR' if count == 1 else 'PRs'}", '—')
    lines = ["### Recent Activity", "", "Project activity & contributions over the last 60 days.", ""]
    if entries:
        lines.extend(["| Project | Activity | Latest release |", "| :--- | :--- | :--- |"])
        lines.extend(f"| {project} | {activity} | {release} |" for _, project, activity, release in sorted(entries.values(), reverse=True)[:10])
    else:
        lines.append("_No public activity in this period._")
    lines.extend(["", f"<sub>Updated {updated.strftime('%b %d, %Y')} · Refreshes daily</sub>"])
    return "\n".join(lines)


def update_readme(path: Path = README, api: GitHub | None = None, owner: str | None = None) -> bool:
    original = path.read_text(encoding="utf-8")
    api = api or GitHub(os.environ.get("GITHUB_TOKEN"))
    owner = owner or owner_from_environment()
    now = dt.datetime.now(dt.timezone.utc)
    selected = collect_selected(api, owner)
    commits, releases, prs = collect(api, owner, now)  # collect before touching README
    selected_section = f"{SELECTED_START}\n{render_selected(selected)}\n{SELECTED_END}"
    section = f"{START}\n{render(commits, releases, prs, now)}\n{UPDATED_PREFIX} {now.date().isoformat()} -->\n{END}"
    count_start = original.count(START)
    count_end = original.count(END)
    selected_start = original.count(SELECTED_START)
    selected_end = original.count(SELECTED_END)
    if count_start > 1 or count_end > 1 or selected_start > 1 or selected_end > 1:
        raise ValueError("README contains duplicate activity markers")
    if count_start != count_end or selected_start != selected_end:
        raise ValueError("README markers are unbalanced")
    if selected_start:
        before, rest = original.split(SELECTED_START, 1)
        _, after = rest.split(SELECTED_END, 1)
        updated = before + selected_section + after
    else:
        updated = original + "\n\n" + selected_section + "\n"
    if count_start:
        before, rest = updated.split(START, 1)
        _, after = rest.split(END, 1)
        updated = before + section + after
    else:
        updated += "\n" + section + "\n"
    if updated != original:
        path.write_text(updated, encoding="utf-8")
    return updated != original


def main() -> int:
    try:
        update_readme()
    except (GitHubError, OSError, ValueError) as exc:
        print(f"profile update skipped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
