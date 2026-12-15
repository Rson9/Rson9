import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import update_profile


class FakeAPI:
    def get(self, path, query=None):
        if path.startswith("/users/"):
            return [{"name": "owned", "full_name": "Rson9/owned", "owner": {"login": "Rson9"}, "visibility": "public", "private": False, "fork": False}, {"name": "fork", "full_name": "Rson9/fork", "owner": {"login": "Rson9"}, "visibility": "public", "private": False, "fork": True}, {"name": "private", "full_name": "Rson9/private", "owner": {"login": "Rson9"}, "visibility": "private", "private": True, "fork": False}]
        if path.endswith("/commits"):
            return [{"sha": "123456789", "author": {"login": "Rson9"}, "commit": {"message": "feat: hello\nbody", "author": {"date": "2026-12-01T00:00:00Z"}}, "html_url": "https://example/commit"}, {"sha": "bad", "author": {"login": "other"}, "commit": {"message": "ignore", "author": {"date": "2026-12-01T00:00:00Z"}}}]
        if path.endswith("/releases/latest"):
            return {"name": "v1.0", "tag_name": "v1", "published_at": "2026-12-02T00:00:00Z", "html_url": "https://example/release"}
        if path == "/search/issues":
            return {"items": [{"title": "Fix it", "closed_at": "2026-12-03T00:00:00Z", "repository_url": "https://api.github.com/repos/other/project", "html_url": "https://example/pr"}]}
        raise AssertionError(path)

    def all_pages(self, path, query, limit=100):
        return self.get(path, query)


class UpdateTests(unittest.TestCase):
    def test_filters_and_replaces_single_section(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            intro = "intro\n\n<!-- SELECTED:START -->\nold selected\n<!-- SELECTED:END -->\n\n"
            path.write_text(intro + update_profile.START + "\nold\n" + update_profile.END + "\n", encoding="utf-8")
            with patch.object(update_profile, "collect_selected", return_value=[]), patch.object(update_profile, "collect", return_value=(
                [{"repo": "owned", "sha": "1234567", "message": "feat: hello", "date": "", "url": "https://example/commit"}],
                [{"repo": "owned", "name": "v1.0", "date": "", "url": "https://example/release"}],
                [{"repo": "other/project", "title": "Fix it", "date": "", "url": "https://example/pr"}],
            )):
                update_profile.update_readme(path, FakeAPI(), "Rson9")
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(update_profile.START), 1)
            self.assertEqual(text.count(update_profile.END), 1)
            self.assertTrue(text.startswith("intro\n\n<!-- SELECTED:START -->"))
            self.assertIn('### Recent Activity', text)
            self.assertIn("owned", text)
            self.assertNotIn("ignore", text)
            self.assertNotIn("[fork]", text)
            self.assertIn("other/project", text)
            self.assertIn("UPDATED:", text)

    def test_collection_filters_and_public_search(self):
        api = FakeAPI()
        with patch.object(api, 'get', wraps=api.get) as get:
            commits, releases, prs = update_profile.collect(api, 'Rson9', dt.datetime(2026, 12, 15, tzinfo=dt.timezone.utc))
        self.assertEqual(len(commits), 3)  # Two owned-project commits and one personal fork commit.
        commit_query = next(call.args[1] for call in get.call_args_list if call.args[0].endswith('/commits'))
        self.assertNotIn('author', commit_query)
        self.assertEqual(sum(c['repo'] == 'owned' for c in commits), 2)
        self.assertEqual(sum(c['repo'] == 'fork' for c in commits), 1)
        fork_query = next(call.args[1] for call in get.call_args_list if call.args[0] == '/repos/Rson9/fork/commits')
        self.assertEqual(fork_query['author'], 'Rson9')
        self.assertFalse(any('/private/' in call.args[0] for call in get.call_args_list))
        self.assertEqual(len(releases), 1)
        self.assertEqual(len(prs), 1)
        query = next(call.args[1]['q'] for call in get.call_args_list if call.args[0] == '/search/issues')
        self.assertIn('is:public', query)
        self.assertIn('merged:>=', query)

    def test_link_escapes_markup(self):
        self.assertNotIn('<script>', update_profile.link('<script>[x]', 'https://example/a(b)'))

    def test_empty_render(self):
        self.assertIn('No public activity', update_profile.render([], [], [], dt.datetime.now(dt.timezone.utc)))

    def test_api_failure_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            original = "keep me\n"
            path.write_text(original, encoding="utf-8")
            class Broken:
                def all_pages(self, *args, **kwargs):
                    raise update_profile.GitHubError("nope")
            with patch.object(update_profile, "collect_selected", side_effect=update_profile.GitHubError("nope")):
                with self.assertRaises(update_profile.GitHubError):
                    update_profile.update_readme(path, Broken(), "Rson9")
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
