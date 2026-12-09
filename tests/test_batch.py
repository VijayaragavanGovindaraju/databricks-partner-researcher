"""Check provenance rules, complete manifests and resumable research."""
import argparse
import asyncio
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError

import agent.batch as batch
from agent.batch import COLUMNS, Page, company_identity, discover_website, evidence_sources, export_csv, parse_llm_json, preflight, read_manifest, run_batch, safe_url, validate_candidates


class BatchTests(unittest.TestCase):
    def setUp(self):
        batch.DISABLED_SERVICES.clear()
        batch.API_FATAL = ""

    def test_executive_requires_literal_quote_and_official_role(self):
        quote = "Alice Kumar is Chief Executive Officer of Example."
        sources = [{"url": "https://example.com/team", "text": quote}]
        valid = {"ceo": {"value": "Alice Kumar", "quote": quote, "url": sources[0]["url"]}}
        values, evidence = validate_candidates(valid, sources, "https://example.com")
        self.assertEqual(values, {"ceo": "Alice Kumar"})
        self.assertEqual(evidence["ceo"]["quote"], quote)
        valid["ceo"]["value"] = "Bob Jones"
        self.assertEqual(validate_candidates(valid, sources, "https://example.com")[0], {})

    def test_third_party_and_wrong_roles_are_rejected(self):
        quote = "Alice Kumar is Chief Information Officer."
        sources = [{"url": "https://example.com/team", "text": quote},
                   {"url": "https://example.com.attacker.test", "text": "Bob Jones CEO"}]
        fields = {"ceo": {"value": "Alice Kumar", "quote": quote, "url": sources[0]["url"]},
                  "cto": {"value": "Bob Jones", "quote": "Bob Jones CEO", "url": sources[1]["url"]}}
        self.assertEqual(validate_candidates(fields, sources, "https://example.com")[0], {})

    def test_export_covers_pending_rows_and_neutralizes_formulas(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "out.csv"
            export_csv(path, [{"company_name": "=Example", "website": "https://example.com"}], {})
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                rows = list(reader)
                self.assertEqual(reader.fieldnames, COLUMNS)
            self.assertEqual(rows[0]["company_name"], "'=Example")
            self.assertEqual(rows[0]["ceo"], "")

    def test_resume_retains_all_partners_without_researching_completed(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, output = Path(directory) / "input.json", Path(directory) / "out.csv"
            seeds = [{"company_name": "A", "website": "https://a.example"},
                     {"company_name": "B", "website": "https://b.example"}]
            manifest.write_text(json.dumps(seeds))
            args = argparse.Namespace(input=str(manifest), output=str(output), checkpoint=None,
                                      workers=2, limit=1, no_ai=True, retry_failed=False, refresh=False)
            async def result(seed, use_ai):
                return {"record": seed, "seed_website": seed["website"], "status": "completed",
                        "missing_fields": ["ceo", "cto", "email"], "errors": []}
            mocked = AsyncMock(side_effect=result)
            with patch("agent.batch.research", mocked):
                first = asyncio.run(run_batch(args))
                second = asyncio.run(run_batch(args))
                third = asyncio.run(run_batch(args))
            self.assertEqual(first["pending"], 1)
            self.assertEqual(second["pending"], 0)
            self.assertEqual(third["researched"], 2)
            self.assertEqual(mocked.await_count, 2)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2)

    def test_missing_website_requires_exact_partnership_quote(self):
        quote = "Acme is a Databricks partner delivering analytics solutions."
        search = {"results": [{"url": "https://acme.example/partners", "content": quote}]}
        candidate = {"website": "https://acme.example/", "url": "https://acme.example/partners", "quote": quote}
        response = {"choices": [{"message": {"content": json.dumps(candidate)}}]}
        async def inline(function, *args):
            return function(*args)
        with patch("agent.batch.asyncio.to_thread", side_effect=inline), patch.dict("os.environ", {"TAVILY_API_KEY": "test", "NVIDIA_API_KEY": "test"}, clear=True):
            with patch("agent.batch.fetch", side_effect=[(json.dumps(search), ""), (json.dumps(response), "")]):
                website, sources, evidence = asyncio.run(discover_website({"company_name": "Acme"}))
            self.assertEqual(website, "https://acme.example/")
            self.assertEqual(evidence["website"]["quote"], quote)
            candidate["quote"] = "Acme is a Databricks partner but this is invented."
            response["choices"][0]["message"]["content"] = json.dumps(candidate)
            with patch("agent.batch.fetch", side_effect=[(json.dumps(search), ""), (json.dumps(response), "")]):
                self.assertEqual(asyncio.run(discover_website({"company_name": "Acme"}))[0], "")

    def test_preflight_rejects_empty_model_content(self):
        async def inline(function, *args):
            return function(*args)
        response = {"choices": [{"message": {"content": ""}}]}
        with patch("agent.batch.asyncio.to_thread", side_effect=inline), patch.dict("os.environ", {"NVIDIA_API_KEY": "test"}, clear=True):
            with patch("agent.batch.fetch", return_value=(json.dumps(response), "")) as mocked:
                degraded = asyncio.run(preflight())
                self.assertIn("empty content", degraded["llm"])
                payload = mocked.call_args.args[1]
                self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})

    def test_email_must_belong_to_official_company_domain(self):
        quote = "Contact sales@databricks.com or info@acme.example"
        source = {"url": "https://acme.example/contact", "text": quote}
        candidate = {"email": {"value": "sales@databricks.com", "quote": quote, "url": source["url"]}}
        self.assertEqual(validate_candidates(candidate, [source], "https://acme.example")[0], {})
        candidate["email"]["value"] = "info@acme.example"
        self.assertEqual(validate_candidates(candidate, [source], "https://acme.example")[0]["email"], "info@acme.example")

    def test_website_company_identity_ignores_generic_tokens(self):
        self.assertFalse(company_identity("Global Solutions Databricks partner", "Acme Global Solutions"))
        self.assertFalse(company_identity("Acme is a Databricks partner", "Acme Nimbus Solutions"))
        self.assertFalse(company_identity("AcmeOther is a Databricks partner", "Acme Solutions"))
        self.assertTrue(company_identity("Acme Nimbus is a Databricks partner", "Acme Nimbus Solutions"))
        self.assertEqual(safe_url("https://acme.example"), "https://acme.example/")

    def test_json_parser_accepts_complete_object_with_trailing_prose(self):
        self.assertEqual(parse_llm_json('```json\n{"value":"braces { inside } text"}\n``` extra text'), {"value": "braces { inside } text"})
        self.assertIsNone(parse_llm_json("null"))
        with self.assertRaises(ValueError):
            parse_llm_json('{"value":')

    def test_role_excerpts_preserve_late_executive_evidence_before_general_pages(self):
        quote = "Imran Aftab, CEO & Co-Founder"
        sources = [{"url": "https://example.com/news", "text": "generic news " * 20000},
                   {"url": "https://example.com/about", "text": "navigation " * 20000 + quote + " biography"}]
        compressed = evidence_sources(sources)
        self.assertEqual(compressed[0]["url"], sources[1]["url"])
        self.assertIn(quote, compressed[0]["text"])
        self.assertLess(len(compressed[0]["text"]), 2500)
        candidate = {"ceo": {"value": "Imran Aftab", "quote": quote, "url": sources[1]["url"]}}
        self.assertEqual(validate_candidates(candidate, sources, "https://example.com")[0]["ceo"], "Imran Aftab")

    def test_noncurrent_executive_quotes_are_rejected(self):
        for label in ("former CEO", "previous CEO", "ex-CEO", "incoming CEO", "future CEO", "CEO-elect", "will become CEO"):
            quote = "Alice Kumar is the " + label
            url = "https://example.com/team"
            values, _ = validate_candidates({"ceo": {"value": "Alice Kumar", "quote": quote, "url": url}}, [{"url": url, "text": quote}], "https://example.com")
            self.assertEqual(values, {}, label)

    def test_preflight_failure_persists_summary_with_pending_count(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, output = Path(directory) / "input.json", Path(directory) / "out.csv"
            manifest.write_text(json.dumps([{"company_name": "A", "website": "https://a.example"}]))
            args = argparse.Namespace(input=str(manifest), output=str(output), checkpoint=None,
                                      workers=1, limit=0, no_ai=False, retry_failed=False, refresh=False)
            error = HTTPError("https://api.example", 401, "Unauthorized", {}, None)
            with patch("agent.batch.preflight", AsyncMock(side_effect=error)):
                with self.assertRaises(HTTPError):
                    asyncio.run(run_batch(args))
            summary = json.loads(output.with_suffix(".summary.json").read_text())
            self.assertEqual(summary["pending"], 1)
            self.assertIn("HTTP 401", summary["halted_reason"])

    def test_search_quota_degrades_once_and_all_public_pages_continue(self):
        async def inline(function, *args):
            return function(*args)
        with tempfile.TemporaryDirectory() as directory:
            manifest, output = Path(directory) / "input.json", Path(directory) / "out.csv"
            manifest.write_text(json.dumps([{"company_name": "A", "website": "https://a.example/"}, {"company_name": "B", "website": "https://b.example/"}]))
            args = argparse.Namespace(input=str(manifest), output=str(output), checkpoint=None, workers=2, limit=0, no_ai=False, retry_failed=False, refresh=False)
            calls = {"search": 0, "pages": 0}
            def network(url, payload=None, headers=None):
                if "tavily" in url:
                    calls["search"] += 1
                    raise HTTPError(url, 402, "Quota", {}, None)
                calls["pages"] += 1
                domain = url.split("/")[2]
                return (f"<p>Contact info@{domain}</p>", url)
            with patch.dict("os.environ", {"TAVILY_API_KEY": "test"}, clear=True), patch("agent.batch.fetch", side_effect=network), patch("agent.batch.asyncio.to_thread", side_effect=inline):
                summary = asyncio.run(run_batch(args))
            self.assertEqual(calls, {"search": 1, "pages": 2})
            self.assertEqual(summary["pending"], 0)
            self.assertEqual(summary["attempted"], 2)
            self.assertEqual(summary["field_coverage"]["email"], 2)
            self.assertIn("HTTP 402", summary["degraded_services"]["search"])
            self.assertIsNone(summary["halted_reason"])

    def test_actual_search_plan_limit_stops_search_without_disabling_llm(self):
        class Response:
            url = "https://integrate.api.nvidia.com/v1/chat/completions"
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return b"{}"
        error = HTTPError("https://api.tavily.com/search", 432, "Plan limit", {}, None)
        with patch("agent.batch.urlopen", side_effect=[error, Response()]) as opened, patch("agent.batch.time.sleep"):
            with self.assertRaises(HTTPError):
                batch.fetch("https://api.tavily.com/search", {"query": "test"})
            with self.assertRaisesRegex(RuntimeError, "Service unavailable: search"):
                batch.fetch("https://api.tavily.com/search", {"query": "test"})
            self.assertEqual(batch.fetch("https://integrate.api.nvidia.com/v1/chat/completions", {"model": "test"})[0], "{}")
        self.assertEqual(opened.call_count, 2)
        self.assertIn("HTTP 432", batch.DISABLED_SERVICES["search"])
        self.assertNotIn("llm", batch.DISABLED_SERVICES)

    def test_published_mailto_is_retained_when_anchor_only_says_email_us(self):
        page = Page()
        page.feed('<a href="mailto:info%40acme.example?subject=Project%20request">Email us</a>')
        self.assertIn("Email us", page.text)
        self.assertIn("info@acme.example", page.text)
        self.assertNotIn("Project", page.text)
        source = {"url": "https://acme.example/contact", "text": page.text}
        candidate = {"email": {"value": "info@acme.example", "quote": "info@acme.example", "url": source["url"]}}
        self.assertEqual(validate_candidates(candidate, [source], "https://acme.example")[0]["email"], "info@acme.example")
        self.assertEqual(validate_candidates(candidate, [source], "https://other.example")[0], {})

    def test_manifest_deduplicates_and_validates_websites(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            path.write_text(json.dumps([{"company_name": "A", "website": "javascript:alert(1)"},
                                        {"company_name": "a", "website": "https://a.example"}]))
            records = read_manifest(path)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["website"], "")


if __name__ == "__main__":
    unittest.main()
