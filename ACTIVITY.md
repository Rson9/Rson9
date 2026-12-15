# Profile activity

The recent activity section of the profile README refreshes daily using GitHub Actions at 00:17 UTC (08:17 China Standard Time). Scheduled runs may be delayed by GitHub.

## Coverage

- Rolling 60-day window of public activity.
- All authors' commits on the default branches of public, non-fork repositories owned by Rson9; these counts describe project activity, not only Rson9's personal contributions. The profile repository is excluded.
- Fork repositories are included when Rson9 has authored commits on their default branches within the window. Upstream authors' commits are excluded for forks.
- The latest stable release for each personal repository, if published within the window. For forks, the release must be published by Rson9.
- Merged pull requests authored by Rson9 in repositories owned by other users or organizations.
- Up to 10 projects, ordered by their most recent collected activity.

Collection is limited to 1,000 personal repositories, 100 commits per repository, and 100 matching external pull requests. Counts at the commit limit appear as `100+`. GitHub API indexing and author attribution can affect the results. Private activity is excluded.

## Updating

The workflow can also be run manually from the repository's **Actions → Update profile activity → Run workflow** menu. It uses the built-in `GITHUB_TOKEN`; no additional secret is required.

Only the generated activity section is replaced. If data collection fails, the existing README is kept and the workflow reports a failure.
