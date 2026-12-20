import shutil
import unittest
from unittest.mock import patch

from evolve.library import Invalid
from tools import automerge as bot

from tests import fixture, test_gate

BASE, HEAD, TREE, RESULT = (x * 40 for x in "abcd")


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


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.pr = dict(
            number=7,
            body="EVOLVE-Terms: " + bot.terms.VERSION,
            state="open",
            draft=False,
            merged=False,
            mergeable=True,
            mergeable_state="clean",
            head=dict(sha=HEAD),
            base=dict(sha=BASE, ref="main", repo=dict(id=bot.REPO_ID, full_name=bot.REPO)),
        )
        self.ticket = dict(
            **bot.identify(self.pr), checker=bot.checker_id(), source=223, run=101, attempt=2
        )
        self.receipt = dict(**self.ticket, tree=TREE, evidence="sha256:" + "a" * 64)
        self.rules = policy()
        self.writes = []
        self.base = BASE
        self.tree = TREE
        self.accepted = True

    def api(self, path, data=None):
        if data is not None:
            self.assertEqual(path, "pulls/7/merge")
            self.writes.append(data)
            return dict(merged=self.accepted, sha=RESULT)
        return {
            "pulls/7": self.pr,
            f"commits/{HEAD}/pulls": [self.pr],
            f"git/commits/{self.ticket['head']}": dict(tree=dict(sha=self.tree)),
            "rules/branches/main": self.rules,
            "git/ref/heads/main": dict(object=dict(sha=self.base)),
            f"git/commits/{RESULT}": dict(tree=dict(sha=self.tree), parents=[dict(sha=self.base)]),
        }[path]

    def publish(self):
        with patch("builtins.print"):
            bot.publish(self.ticket, self.receipt, self.api, lambda _: None)

    def test_event_origin(self):
        env = dict(
            GITHUB_EVENT_NAME="workflow_run",
            GITHUB_REPOSITORY=bot.REPO,
            GITHUB_REF="refs/heads/main",
            GITHUB_SHA=BASE,
            GITHUB_RUN_ID="101",
            GITHUB_RUN_ATTEMPT="2",
        )
        run = dict(
            event="pull_request",
            conclusion="success",
            path=".github/workflows/verify.yml",
            head_sha=HEAD,
            id=223,
        )

        def read(**changes):
            return bot.context(dict(repository=dict(id=bot.REPO_ID), workflow_run={**run, **changes}), env)

        self.assertEqual(dict(**read(), number=7), self.ticket)
        for change in (
            dict(event="push"),
            dict(conclusion="failure"),
            dict(path="untrusted.yml"),
            dict(head_sha="main"),
        ):
            with self.assertRaises(Invalid):
                read(**change)

    def test_exact_squash(self):
        self.assertEqual(bot.select(self.ticket, self.api), 7)
        self.publish()
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.writes[0]["sha"], HEAD)
        self.assertEqual(self.writes[0]["merge_method"], "squash")

    def test_unknown_draft_and_ambiguous(self):
        self.assertIsNone(bot.select(self.ticket, lambda _: []))
        self.assertIsNone(bot.select(self.ticket, lambda _: [dict(self.pr, draft=True)]))
        with self.assertRaises(Invalid):
            bot.select(self.ticket, lambda _: [self.pr, self.pr])

    def test_receipt_binding(self):
        original = self.receipt
        for field in self.ticket:
            self.receipt = dict(original, **{field: "0" * 40})
            with self.assertRaises(Invalid):
                self.publish()
        self.assertFalse(self.writes)

    def test_changed_or_blocked(self):
        original = self.pr
        for delta in (
            dict(merged=True),
            dict(state="closed"),
            dict(draft=True),
            dict(mergeable=False),
            dict(mergeable=None),
            dict(mergeable_state="blocked"),
            dict(mergeable_state="behind"),
            dict(head=dict(sha=BASE)),
            dict(base=dict(original["base"], ref="other")),
        ):
            self.pr = dict(original, **delta)
            with self.assertRaises((Invalid, TimeoutError)):
                self.publish()
        self.pr = original
        self.base = HEAD
        with self.assertRaises(Invalid):
            self.publish()
        self.base = BASE
        self.tree = BASE
        with self.assertRaises(Invalid):
            self.publish()
        self.assertFalse(self.writes)

    def test_terms_and_pause_gate(self):
        from tools.terms import accepted, active

        self.assertTrue(accepted(self.pr))
        for value in ("", None, "EVOLVE-Terms: outdated", self.pr["body"] + "\nEVOLVE-Terms: outdated"):
            self.pr["body"] = value
            self.assertIsNone(bot.select(self.ticket, self.api))
            with self.assertRaises(Invalid):
                self.publish()
        self.assertFalse(self.writes)
        self.assertTrue(active({}))
        for value in ("1", "true", "unknown"):
            self.assertFalse(active({"EVOLVE_ADMISSION_PAUSED": value}))

    def test_required_thread_resolution_is_a_positive_requirement(self):
        settings = self.rules[2]["parameters"]
        for invalid in (False, None, 1):
            settings["required_review_thread_resolution"] = invalid
            with self.assertRaisesRegex(Invalid, "Missing owner review"):
                self.publish()
        settings.pop("required_review_thread_resolution")
        settings["require_review_thread_resolution"] = True
        with self.assertRaisesRegex(Invalid, "Missing owner review"):
            self.publish()
        self.assertFalse(self.writes)

    def test_rule_changes(self):
        for i in range(4):
            self.rules = policy()
            self.rules.pop(i)
            with self.assertRaises((Invalid, RuntimeError)):
                self.publish()
        self.rules = policy()
        self.rules[-1]["parameters"]["strict_required_status_checks_policy"] = False
        with self.assertRaises(RuntimeError):
            self.publish()
        self.rules = policy()
        self.rules[-1]["parameters"]["required_status_checks"][0]["integration_id"] = 7
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertFalse(self.writes)

    def test_synthetic_binding(self):
        raw = f"tree {TREE}\nparent {BASE}\nparent {HEAD}\n\nparent ignored".encode()
        with patch.object(bot, "git", side_effect=[raw, TREE, TREE]):
            bot.checked_merge(".", self.ticket)
        with patch.object(bot, "git", side_effect=[raw, TREE, BASE]), self.assertRaises(Invalid):
            bot.checked_merge(".", self.ticket)
        with (
            patch.object(bot, "git", return_value=raw.replace(HEAD.encode(), TREE.encode())),
            self.assertRaises(Invalid),
        ):
            bot.checked_merge(".", self.ticket)

    def test_refusal_is_terminal(self):
        self.accepted = False
        with self.assertRaises(Invalid):
            self.publish()
        self.assertEqual(len(self.writes), 1)

    @unittest.skipUnless(shutil.which("lean"), "Lean required for admission")
    def test_real_proof_to_merge(self):
        trees = test_gate.TreeTests()
        trees.setUp()
        self.addCleanup(trees.doCleanups)
        self.ticket.update(base=trees.base, head=trees.tree([trees.first, trees.next], b"policy change"))
        self.assertIsNone(bot.prove(self.ticket, trees.repo))
        baseline = fixture.original()
        records = [baseline.get(key) for key in baseline.objects]
        old = baseline.family("prefill.blocks")
        addition = dict(
            kind="rewrite",
            name="prefill.long",
            match=["prefill"],
            parameters={},
            plan=[dict(op="ingest", args=dict(mode="fused", tokens=4096))],
            trial=dict(
                baseline=old.id,
                baseline_parameters={},
                parameters={},
                objective="prompt_steps",
                workload=dict(batch=1, prompt=8192),
            ),
        )
        self.ticket.update(base=trees.tree(records), head=trees.tree([*records, addition]))
        with patch("builtins.print"):
            proof = bot.prove(self.ticket, trees.repo)
        self.assertEqual(proof["tree"], self.ticket["head"])
        self.assertEqual(proof["checker"], bot.checker_id())
        self.pr["base"]["sha"] = self.base = self.ticket["base"]
        self.pr["head"]["sha"] = self.tree = self.ticket["head"]
        self.receipt = proof
        self.publish()
        self.assertEqual(self.writes.pop()["sha"], self.tree)
        with patch.object(bot, "evaluate", side_effect=Invalid("proof failed")), self.assertRaises(Invalid):
            bot.prove(self.ticket, trees.repo)
        self.assertFalse(self.writes)
