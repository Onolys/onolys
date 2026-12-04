import _paths  # noqa: F401
import json
import unittest
from datetime import date
from pathlib import Path

from sources import providers

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text())


class FakeGet:
    """Serves recorded bodies in order and remembers each call's params."""

    def __init__(self, *bodies):
        self.bodies, self.calls = list(bodies), []

    def __call__(self, url, headers, params):
        self.calls.append((url, dict(headers), dict(params)))
        return self.bodies.pop(0)


class PagingTests(unittest.TestCase):
    def test_follows_next_page_until_has_more_false(self):
        get = FakeGet(load("anthropic_cost_page1.json"), load("anthropic_cost_page2.json"))
        buckets = providers.paged_get("u", {}, {"limit": 31}, get)
        self.assertEqual(len(buckets), 3)
        self.assertNotIn("page", get.calls[0][2])
        self.assertEqual(get.calls[1][2]["page"], "page_abc")


class AnthropicTests(unittest.TestCase):
    def fetch(self):
        get = FakeGet(load("anthropic_cost_page1.json"), load("anthropic_cost_page2.json"),
                      load("anthropic_usage.json"))
        return providers.fetch_anthropic("k", date(2026, 11, 1), date(2026, 11, 4), get), get

    def test_amount_is_cents_string_converted_to_usd(self):
        out, _ = self.fetch()
        by = {(r["day"], r["workspace_id"]): r["cost_usd"] for r in out["costs"]}
        self.assertAlmostEqual(by[("2026-11-01", "wrkspc_prod")], 1.2345)
        self.assertAlmostEqual(by[("2026-11-03", "wrkspc_unknown")], 10.005)

    def test_null_workspace_is_default_and_empty_bucket_has_no_rows(self):
        out, _ = self.fetch()
        self.assertEqual(sum(r["workspace_id"] == "default" for r in out["costs"]), 1)
        self.assertEqual(len(out["costs"]), 3)  # the empty 2026-11-02 bucket adds nothing

    def test_request_params_daily_group_workspace_and_auth(self):
        _, get = self.fetch()
        url, headers, params = get.calls[0]
        self.assertTrue(url.endswith("/cost_report"))
        self.assertEqual(params["bucket_width"], "1d")
        self.assertIn("workspace_id", params["group_by[]"])
        self.assertEqual(params["starting_at"], "2026-11-01T00:00:00Z")
        self.assertEqual(params["ending_at"], "2026-11-04T00:00:00Z")
        self.assertLessEqual(params["limit"], 31)
        self.assertEqual(headers["x-api-key"], "k")
        self.assertTrue(get.calls[2][0].endswith("/usage_report/messages"))

    def test_usage_tokens(self):
        out, _ = self.fetch()
        u = out["usage"][0]
        self.assertEqual((u["input_tokens"], u["cache_creation_tokens"], u["cache_read_tokens"],
                          u["output_tokens"]), (1500, 30, 200, 500))

    def test_no_key_is_skipped_marker_without_calls(self):
        get = FakeGet()
        out = providers.fetch_anthropic(None, date(2026, 11, 1), date(2026, 11, 2), get)
        self.assertEqual(out["status"], "skipped")
        self.assertEqual(get.calls, [])


class OpenAITests(unittest.TestCase):
    def test_costs_usd_value_unix_buckets_and_paging(self):
        get = FakeGet(load("openai_costs_page1.json"), load("openai_costs_page2.json"))
        out = providers.fetch_openai("k", date(2026, 11, 1), date(2026, 11, 3), get)
        self.assertEqual([r["day"] for r in out["costs"]], ["2026-11-01", "2026-11-01", "2026-11-02"])
        self.assertAlmostEqual(sum(r["cost_usd"] for r in out["costs"]), 1.81)
        _, headers, params = get.calls[0]
        self.assertEqual(params["start_time"], 1793491200)
        self.assertEqual(params["end_time"], 1793491200 + 2 * 86400)
        self.assertIn("project_id", params["group_by"])
        self.assertEqual(headers["Authorization"], "Bearer k")
        self.assertEqual(get.calls[1][2]["page"], "next_1")

    def test_no_key_skipped(self):
        self.assertEqual(providers.fetch_openai("", date(2026, 11, 1), date(2026, 11, 2))["status"], "skipped")


class MappingAndKeyTests(unittest.TestCase):
    def test_unmapped_ids_become_unassigned(self):
        rows = [{"workspace_id": "w1", "cost_usd": 1}, {"workspace_id": "zz", "cost_usd": 2}]
        out = providers.map_to_env(rows, "workspace_id", {"prod": ["w1"], "staging": ["w2"]})
        self.assertEqual([r["env"] for r in out], ["prod", "unassigned"])

    def test_key_order_env_then_secret_then_none(self):
        reader = lambda project, sid: f"secret:{project}:{sid}"  # noqa: E731
        self.assertEqual(providers.get_admin_key("K", "s", "p", {"K": "envval"}, reader), "envval")
        self.assertEqual(providers.get_admin_key("K", "s", "p", {}, reader), "secret:p:s")
        self.assertIsNone(providers.get_admin_key("K", "s", "p", {}, lambda p, s: None))

    def test_lookup_distinguishes_no_key_from_secret_manager_error(self):
        self.assertEqual(providers.lookup_admin_key("K", "s", "p", {"K": "v"}, lambda p, s: None), ("v", None))
        self.assertEqual(providers.lookup_admin_key("K", "s", "p", {}, lambda p, s: "x"), ("x", None))
        self.assertEqual(providers.lookup_admin_key("K", "s", "p", {}, lambda p, s: None), (None, "no key"))

        def boom(p, s):
            raise PermissionError("secret-value-must-not-leak")

        key, reason = providers.lookup_admin_key("K", "s", "p", {}, boom)
        self.assertIsNone(key)
        self.assertEqual(reason, "Secret Manager error: PermissionError")
        self.assertNotIn("leak", reason)


if __name__ == "__main__":
    unittest.main()
