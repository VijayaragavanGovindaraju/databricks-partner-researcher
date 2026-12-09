"""Validate source coverage, exact directory parsing and URL boundaries."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from agent.directory import COLUMNS, discover, parse_feed, save_manifest


def record(name='Example', source_id='1', url=None, body=''):
    return {'title': name, 'id': source_id, 'fieldUrl': {'url': {'path': url}} if url else None,
            'body': {'viewModeFieldFormatter': body}}


class DirectoryTests(unittest.TestCase):
    def test_duplicate_records_preserve_all_source_ids(self):
        result = parse_feed([record(), record('EXAMPLE', '2', 'https://example.com')])
        self.assertEqual(result['raw_count'], 2)
        self.assertEqual(result['unique_companies'], 1)
        self.assertEqual(result['partners'][0]['source_ids'], ['1', '2'])
        self.assertEqual(result['partners'][0]['website'], 'https://example.com')

    def test_internal_profile_is_not_corporate_website(self):
        partner = parse_feed([record(url='/company/partners/example', body='<a href="https://example.com/partners">Site</a>')])['partners'][0]
        self.assertEqual(partner['profile_url'], 'https://www.databricks.com/company/partners/example')
        self.assertEqual(partner['website'], 'https://example.com/partners')

    def test_social_links_and_ambiguous_body_links_do_not_become_websites(self):
        for url in ('https://youtube.com/watch?v=test', 'https://www.linkedin.com/company/example', 'https://sub.twitter.com/example'):
            self.assertEqual(parse_feed([record(url=url)])['partners'][0]['website'], '')
        body = '<a href="https://one.test">One</a><a href="https://two.test">Two</a>'
        self.assertEqual(parse_feed([record(body=body)])['partners'][0]['website'], '')

    def test_plain_body_url_is_used_only_when_explicit(self):
        self.assertEqual(parse_feed([record(body='<p>Visit https://example.com</p>')])['partners'][0]['website'], 'https://example.com')
        self.assertEqual(parse_feed([record(body='Example company without URL')])['partners'][0]['website'], '')

    def test_invalid_feed_fails_instead_of_returning_empty_success(self):
        for payload in ({}, [], [{'title': ''}], [None]):
            with self.assertRaises(ValueError):
                parse_feed(payload)

    def test_five_column_csv_and_snapshot_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.json'
            source.write_text(json.dumps([record()]))
            result = discover(source)
            self.assertIn('source_fetched_at', result)
            output = Path(directory) / 'partners.json'
            csv_path = Path(directory) / 'partners.csv'
            save_manifest(result, output, csv_path)
            with csv_path.open(encoding='utf-8-sig', newline='') as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, COLUMNS)
                self.assertEqual(len(list(reader)), 1)

    def test_committed_snapshot_has_complete_id_coverage(self):
        source = Path(__file__).resolve().parents[1] / 'data' / 'databricks-partners-raw.json'
        if not source.exists():
            self.skipTest('Real feed snapshot is unavailable')
        raw = json.loads(source.read_text())
        result = parse_feed(raw)
        ids = {str(item['id']) for item in raw}
        output_ids = {source_id for item in result['partners'] for source_id in item['source_ids']}
        self.assertEqual(ids, output_ids)
        self.assertEqual(result['raw_count'], len(raw))
        self.assertEqual(result['unique_companies'] + result['duplicate_record_count'], len(raw))


if __name__ == '__main__':
    unittest.main()
