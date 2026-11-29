import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dev_work_integration", ROOT / "manage-dev-work" / "scripts" / "dev_work.py")
DEV_WORK = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = DEV_WORK
SPEC.loader.exec_module(DEV_WORK)


class CrossSkillIntegrationTests(unittest.TestCase):
    def test_parallel_branches_can_restore_both_live_indexes(self):
        feature_source = (ROOT / "docs/features/manage-feature-docs.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args, check=True):
                return subprocess.run(
                    ["git", "-C", str(repo), "-c", "user.name=Test", "-c",
                     "user.email=test@example.com", "-c", "commit.gpgsign=false", *args],
                    check=check, capture_output=True, text=True,
                )

            def cli(skill, command, *args):
                return subprocess.run(
                    [sys.executable, str(ROOT / skill / "scripts" / command[0]), command[1],
                     "--repo", str(repo), *args],
                    check=True, capture_output=True, text=True,
                ).stdout.strip()

            feature_skill = "manage-feature-docs"
            dev_skill = "manage-dev-work"

            def feature(command, *args):
                return cli(feature_skill, ("feature_docs.py", command), *args)

            def work(command, *args):
                return cli(dev_skill, ("dev_work.py", command), *args)

            feature_dir = repo / "docs/features"
            shared = feature_dir / "manage-feature-docs.md"
            indexes = [
                (Path("docs/features/index.md"), feature_skill, feature),
                (Path("docs/work-items/index.md"), dev_skill, work),
            ]
            git("init", "-q")
            feature_dir.mkdir(parents=True)
            shared.write_text(feature_source, encoding="utf-8")
            feature("sync-index")
            old_id = "WORK-20261101-001"
            work("init", "--id", old_id, "--title", "baseline", "--type", "change", "--risk", "low")
            git("add", "docs")
            git("commit", "-qm", "baseline")
            base = git("rev-parse", "HEAD").stdout.strip()
            ids = []
            for branch, section in (("left", "业务行为"), ("right", "安全与权限")):
                git("switch", "-qc", branch, base)
                ids.append(Path(work("init", "--title", branch, "--type", "change", "--risk", "low")).stem)
                branch_feature = feature_source.replace(
                    "<!-- feature-id: manage-feature-docs -->", f"<!-- feature-id: {branch}-feature -->"
                )
                (feature_dir / f"{branch}-feature.md").write_text(branch_feature, encoding="utf-8")
                shared.write_text(feature_source.replace(
                    f"## {section}\n\n", f"## {section}\n\n{branch} verified behavior.\n\n"
                ), encoding="utf-8")
                feature("sync-index")
                for relative_path, skill, _ in indexes:
                    path = repo / relative_path
                    marker = f"<!-- {skill}:index:start -->"
                    path.write_text(path.read_text(encoding="utf-8").replace(
                        marker, f"{branch} catalog note.\n\n{marker}"
                    ), encoding="utf-8")
                git("add", "docs")
                git("commit", "-qm", branch)

            self.assertNotEqual(*ids)
            for work_id in ids:
                self.assertRegex(work_id, r"^WORK-\d{8}-[0-9a-f]{12}$")
            self.assertEqual(ids[0][:13], ids[1][:13])
            merge = git("merge", "--no-commit", "--no-ff", "left", check=False)
            self.assertEqual(merge.returncode, 1, merge.stdout + merge.stderr)
            conflicts = git("diff", "--name-only", "--diff-filter=U").stdout.splitlines()
            self.assertCountEqual(conflicts, [path.as_posix() for path, _, _ in indexes])
            for relative_path, skill, sync in indexes:
                marker = f"<!-- {skill}:index:start -->"
                ours = git("show", f":2:{relative_path.as_posix()}").stdout
                theirs = git("show", f":3:{relative_path.as_posix()}").stdout
                self.assertIn("right catalog note.", ours.partition(marker)[0])
                self.assertIn("left catalog note.", theirs.partition(marker)[0])
                prefix = ours.partition(marker)[0].replace(
                    "right catalog note.\n", "right catalog note.\n\nleft catalog note.\n"
                )
                path = repo / relative_path
                path.write_text(f"{prefix}{marker}\n<!-- {skill}:index:end -->\n", encoding="utf-8")
                sync("sync-index")
                restored = path.read_bytes()
                for branch in ("left", "right"):
                    self.assertIn(f"{branch} catalog note.".encode(), restored)
                sync("sync-index")
                self.assertEqual(path.read_bytes(), restored)
                git("add", relative_path.as_posix())

            for work_id in [old_id, *ids]:
                self.assertTrue(work("status", "--id", work_id).startswith(work_id + "\t"))
                work("validate", "--id", work_id)
            for branch in ("left", "right"):
                self.assertIn(f"{branch}-feature", feature("find", "--query", f"{branch}-feature"))
                self.assertIn(f"{branch} verified behavior.", shared.read_text(encoding="utf-8"))
            feature("validate")
            self.assertEqual(git("diff", "--name-only", "--diff-filter=U").stdout, "")

    def test_snapshot_cli_agrees_across_both_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
            (repo / "main.py").write_text("value = 1\n", encoding="utf-8")
            scripts = (
                ROOT / "manage-feature-docs/scripts/feature_docs.py",
                ROOT / "manage-dev-work/scripts/dev_work.py",
            )
            def snapshots():
                return [subprocess.run([sys.executable, str(script), "snapshot", "--repo", str(repo)],
                                       check=True, capture_output=True, text=True).stdout.strip()
                        for script in scripts]
            first = snapshots()
            self.assertEqual(first[0], first[1])
            subprocess.run(["git", "-C", str(repo), "add", "main.py"], check=True)
            self.assertEqual(first, snapshots())
            (repo / "main.py").write_text("value = 2\n", encoding="utf-8")
            second = snapshots()
            self.assertEqual(second[0], second[1])
            self.assertNotEqual(first[0], second[0])

    def test_dev_work_uses_sibling_canonical_feature_validator(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            feature = repo / "docs" / "features" / "ghost.md"
            feature.parent.mkdir(parents=True)
            feature.write_text("invalid feature document", encoding="utf-8")
            errors = DEV_WORK.canonical_feature_validation_errors(repo, ("ghost",), None)
            self.assertTrue(errors, errors)
            self.assertTrue(any("Feature Doc ghost" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
