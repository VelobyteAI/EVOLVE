import io
import json
import os
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evolve import gate, probe
from evolve.library import Invalid, identity
from evolve.library.manifest import package_bytes
from tools import automerge as bot

from .support import proposal


def policy():
    return [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "pull_request",
            "parameters": dict(
                require_code_owner_review=True,
                dismiss_stale_reviews_on_push=True,
                allowed_merge_methods=["squash"],
                required_review_thread_resolution=True,
            ),
        },
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [
                    dict(context=c, integration_id=15368) for c in ("framework", "report")
                ],
            },
        },
    ]


class Trees:
    def __init__(self, repo):
        self.repo = repo
        self.cache = {}
        gate.git(repo, "init", "--quiet", "--object-format=sha1")

    def blob(self, body):
        if body not in self.cache:
            self.cache[body] = (
                gate.git(self.repo, "hash-object", "-w", "--stdin", input=body).decode().strip()
            )
        return self.cache[body]

    def group(self, records):
        lines = "".join(row + "\n" for row in records).encode()
        return gate.git(self.repo, "mktree", input=lines).decode().strip()

    def tree(self, items, policy=b"approved", extra=()):
        rows = [
            f"100644 blob {self.blob(package_bytes(item))}\t{identity(item)[7:]}.json" for item in items
        ]
        lib = self.group([*rows, *extra])
        trusted = self.group([f"100644 blob {self.blob(policy)}\tchecker.py"])
        return self.group([f"040000 tree {lib}\tlibrary", f"040000 tree {trusted}\tframework"])


class Admission(TestCase):
    def test_admit_only_the_bound_addition(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        trees = Trees(self.enterContext(TemporaryDirectory()))
        original, record = proposal()
        proposed = [*original, record]
        base, head = trees.tree(original), trees.tree(proposed)
        with (
            patch.object(gate, "check", side_effect=AssertionError("premature proof")),
            patch.object(probe, "verified", side_effect=AssertionError("premature execution")),
        ):
            accepted = gate.preflight(trees.repo, base, head)
            self.assertEqual(accepted["decision"], "proof-required")
            self.assertNotIn("evidence", accepted)
            self.assertEqual(accepted["additions"], [identity(record)])
            self.assertEqual(accepted["gains"][identity(record)]["kind"], "fewer-prompt-steps")
            for changed in (trees.tree(proposed, b"changed"), trees.tree(proposed[1:])):
                with self.assertRaises(Invalid):
                    gate.preflight(trees.repo, base, changed)
                self.assertEqual(gate.evaluate(trees.repo, base, changed)["decision"], "framework-review")
            for mode, body in (
                ("120000", b"link"),
                ("100755", package_bytes(record)),
                ("100644", package_bytes(record) + b"\n"),
            ):
                row = f"{mode} blob {trees.blob(body)}\t{identity(record)[7:]}.json"
                with self.assertRaises(Invalid):
                    gate.preflight(trees.repo, base, trees.tree(original, extra=[row]))

        repo = dict(id=bot.REPO_ID, full_name=bot.REPO)
        pr = dict(
            number=7,
            state="open",
            draft=False,
            merged=False,
            mergeable=True,
            mergeable_state="clean",
            base=dict(ref="main", sha=base, repo=repo),
            head=dict(sha=head),
        )
        run = dict(
            id=223,
            run_attempt=1,
            event="pull_request",
            status="completed",
            conclusion="success",
            path=".github/workflows/verify.yml",
            head_sha=head,
            repository=repo,
        )
        env = dict(
            GITHUB_EVENT_NAME="workflow_run",
            GITHUB_REPOSITORY=bot.REPO,
            GITHUB_REF="refs/heads/main",
            GITHUB_SHA=base,
            GITHUB_RUN_ID="101",
            GITHUB_RUN_ATTEMPT="1",
        )
        ticket = bot.context(dict(repository=repo, workflow_run=run), env)
        self.assertFalse(bot.active(dict(EVOLVE_ADMISSION_PAUSED="1")))
        self.assertTrue(bot.active({}))
        self.assertIsNone(bot.select(ticket, lambda _: [dict(pr, draft=True)]))
        ticket["number"] = bot.select(ticket, lambda _: [pr])
        self.assertEqual(ticket["number"], 7)
        with self.assertRaises(Invalid):
            bot.context(dict(repository=repo, workflow_run=dict(run, conclusion="failure")), env)
        receipt = self.receipt(ticket, trees, accepted)
        self.assertEqual(receipt["tree"], head)
        self.assertEqual(receipt["checker"], accepted["checker"])
        self.check_publication(ticket, receipt, run, pr)

    def receipt(self, ticket, trees, accepted):
        if os.environ.get("EVOLVE_PROOF_KIT_ID") or os.environ.get("GITHUB_ACTIONS") == "true":
            self.assertTrue(os.environ.get("EVOLVE_PROOF_KIT_ID"))
            with redirect_stdout(io.StringIO()) as output:
                receipt = bot.prove(ticket, trees.repo)
            result = json.loads(output.getvalue())
            self.assertEqual(result["decision"], "library-pass")
            self.assertEqual(result["snapshot"], accepted["snapshot"])
            self.assertGreater(result["evidence"]["obligations"], 0)
            self.assertGreater(result["reference"]["controller"]["checked"], 0)
            self.assertEqual(receipt["evidence"], identity(result))
            return receipt
        candidate, _ = gate.classify(trees.repo, ticket["base"], ticket["head"])
        self.assertTrue(probe.exercise(candidate, accepted["additions"])["samples"])
        return dict(**ticket, tree=ticket["head"], evidence=identity("synthetic-policy-test"))

    def check_publication(self, ticket, receipt, run, pr):
        base, head = ticket["base"], ticket["head"]
        result = "d" * 40
        state = {
            "pulls/7": pr,
            f"git/commits/{head}": dict(tree=dict(sha=head)),
            "rules/branches/main": policy(),
            "actions/runs/223": run,
            "git/ref/heads/main": dict(object=dict(sha=base)),
            f"git/commits/{result}": dict(tree=dict(sha=head), parents=[dict(sha=base)]),
        }
        writes = []

        def simulated_github(path, data=None):
            if data is None:
                return state[path]
            self.assertEqual(path, "pulls/7/merge")
            writes.append(data)
            return dict(merged=True, sha=result)

        with self.assertRaises(Invalid):
            bot.publish(ticket, dict(receipt, attempt=2), simulated_github)
        for key, value in (
            ("actions/runs/223", dict(run, run_attempt=2)),
            ("git/ref/heads/main", dict(object=dict(sha=head))),
            (f"git/commits/{head}", dict(tree=dict(sha=base))),
            ("pulls/7", dict(pr, head=dict(sha=base))),
            ("rules/branches/main", policy()[:-1]),
        ):
            with patch.dict(state, {key: value}), self.assertRaises((Invalid, RuntimeError)):
                bot.publish(ticket, receipt, simulated_github)
        self.assertFalse(writes)
        bot.publish(ticket, receipt, simulated_github)
        self.assertEqual([(row["sha"], row["merge_method"]) for row in writes], [(head, "squash")])
        self.assertIn(receipt["evidence"], writes[0]["commit_message"])
