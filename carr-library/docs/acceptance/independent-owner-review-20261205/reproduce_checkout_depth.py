"""Synthetic Git-only proof of owner-binding ancestry visibility.

This creates no application package and runs no application tests. All commit
objects are tiny empty-tree fixtures; only their parent topology matches the
reviewed owner-source relationship.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile


ENV = dict(os.environ, GIT_AUTHOR_NAME="Fixture",
           GIT_AUTHOR_EMAIL="fixture@example.invalid",
           GIT_COMMITTER_NAME="Fixture",
           GIT_COMMITTER_EMAIL="fixture@example.invalid")


def run(arguments, cwd=None, data=None):
    result = subprocess.run(arguments, cwd=cwd, env=ENV, input=data,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            check=True)
    return result.stdout.decode().strip()


def main():
    topology = [("canonical", []), ("composed", []),
                ("integration", ["canonical", "composed"]),
                ("C2", ["integration"]), ("K", ["C2"]),
                ("d9", ["C2"]), ("L", ["d9", "K"]),
                ("R", ["d9"]), ("M", ["R", "L"])]
    with tempfile.TemporaryDirectory(prefix="owner-depth-proof-") as folder:
        root = Path(folder)
        origin = root / "graph.git"
        run(["git", "init", "--bare", str(origin)])
        tree = run(["git", "mktree"], origin, b"")
        commits = {}
        for name, parents in topology:
            arguments = ["git", "commit-tree", tree]
            for parent in parents:
                arguments += ["-p", commits[parent]]
            commits[name] = run(arguments, origin, (name + "\n").encode())
            run(["git", "update-ref", "refs/heads/" + name, commits[name]], origin)

        cases = []
        for branch, depth in [("L", 5), ("M", 5), ("M", 6)]:
            clone = root / (branch + str(depth))
            run(["git", "clone", "--quiet", "--depth", str(depth),
                 "--single-branch", "--branch", branch, origin.as_uri(), str(clone)])
            parents = run(["git", "show", "-s", "--format=%P",
                           commits["integration"]], clone).split()
            cases.append({"branch": branch, "depth": depth,
                          "integration_parent_count": len(parents),
                          "integration_parents": parents})
        assert [case["integration_parent_count"] for case in cases] == [2, 0, 2]

    record = {
        "status": "PASS",
        "scope": "Synthetic Git DAG only; not product or native execution",
        "topology": dict(topology),
        "cases": cases,
        "conclusion": "M with raw source R over d9 and prior owner L needs depth >=6 for the retained integration parent assertion. L succeeds with depth5.",
    }
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
