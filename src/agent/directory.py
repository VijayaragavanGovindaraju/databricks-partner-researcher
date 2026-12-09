"""Enumerate the public Databricks directory without guessing sitemap names."""
import argparse
import csv
import html
import json
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

DIRECTORY_URL = 'https://www.databricks.com/partners/partner-directory'
FEED_URL = 'https://www.databricks.com/en-partners-assets/data/partner/all/en.json'
COLUMNS = ['ceo', 'company_name', 'cto', 'email', 'website']
NON_CORPORATE_HOSTS = {'linkedin.com', 'youtube.com', 'youtu.be', 'facebook.com',
                       'instagram.com', 'x.com', 'twitter.com', 'tiktok.com',
                       'vimeo.com', 'medium.com', 'crunchbase.com', 'wikipedia.org'}


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.extend(v for k, v in attrs if k == 'href' and v)

    def handle_data(self, data):
        self.text.append(data)


def _external(url):
    try:
        parsed = urlsplit(html.unescape(url).strip())
        host = (parsed.hostname or '').lower()
        return (parsed.scheme in ('http', 'https') and bool(host)
                and not (host == 'databricks.com' or host.endswith('.databricks.com'))
                and not any(host == blocked or host.endswith('.' + blocked)
                            for blocked in NON_CORPORATE_HOSTS))
    except ValueError:
        return False


def parse_feed(payload, source_url=FEED_URL):
    """Preserve all source IDs while merging exact normalized company names."""
    if not isinstance(payload, list) or not payload:
        raise ValueError('Expected a nonempty JSON array from the directory feed')
    companies = {}
    duplicate_names = []
    for index, raw in enumerate(payload):
        if not isinstance(raw, dict) or not isinstance(raw.get('title'), str) or not raw['title'].strip():
            raise ValueError(f'Invalid directory record at index {index}: missing title')
        name = html.unescape(raw['title']).strip()
        key = re.sub(r'\s+', ' ', name).casefold()
        body = (raw.get('body') or {}).get('viewModeFieldFormatter', '') or ''
        parser = _Links()
        parser.feed(body)
        path = (((raw.get('fieldUrl') or {}).get('url') or {}).get('path') or '').strip()
        profile = urljoin(DIRECTORY_URL, path) if path and not _external(path) else DIRECTORY_URL
        website = path if _external(path) else ''
        # Use only explicit body URLs, and only when their external domain is unambiguous.
        candidates = [html.unescape(x).rstrip('.,;)') for x in parser.links + re.findall(r'https?://[^\s<>"\']+', ' '.join(parser.text)) if _external(x)]
        domains = {(urlsplit(x).hostname or '').lower().removeprefix('www.') for x in candidates}
        if not website and len(domains) == 1:
            website = candidates[0]
        source_id = str(raw.get('id', ''))
        item = {'company_name': name, 'website': website, 'profile_url': profile,
                'source_ids': [source_id] if source_id else [], 'directory_source_url': source_url,
                'description': re.sub(r'\s+', ' ', ' '.join(parser.text)).strip(),
                'website_sources': [source_url] if website else []}
        if key in companies:
            duplicate_names.append(name)
            existing = companies[key]
            existing['source_ids'] = list(dict.fromkeys(existing['source_ids'] + item['source_ids']))
            if not existing['website'] and website:
                existing['website'] = website
                existing['website_sources'] = [source_url]
            if existing['profile_url'] == DIRECTORY_URL and profile != DIRECTORY_URL:
                existing['profile_url'] = profile
        else:
            companies[key] = item
    partners = sorted(companies.values(), key=lambda x: x['company_name'].casefold())
    return {'source_url': source_url, 'directory_url': DIRECTORY_URL,
            'collected_at': datetime.now(timezone.utc).isoformat(),
            'raw_count': len(payload), 'unique_companies': len(partners),
            'duplicate_record_count': len(payload) - len(partners),
            'duplicate_names': sorted(set(duplicate_names), key=str.casefold),
            'website_count': sum(bool(x['website']) for x in partners),
            'partners': partners}


def discover(snapshot_path=None, directory_url=DIRECTORY_URL):
    """Read a full saved feed or download the public feed with bounded retries."""
    if snapshot_path:
        payload = json.loads(Path(snapshot_path).read_text(encoding='utf-8'))
    else:
        error = None
        for attempt in range(3):
            try:
                request = Request(FEED_URL, headers={'User-Agent': 'CompanyResearcher/1.0', 'Accept': 'application/json'})
                with urlopen(request, timeout=45) as response:
                    payload = json.load(response)
                break
            except (OSError, ValueError) as exc:
                error = exc
                if attempt < 2:
                    time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f'Directory download failed: {error}. Use --snapshot with a downloaded JSON feed.') from error
    result = parse_feed(payload)
    result['directory_url'] = directory_url
    if snapshot_path:
        result['source_fetched_at'] = datetime.fromtimestamp(
            Path(snapshot_path).stat().st_mtime, timezone.utc).isoformat()
        result['source_fetched_at_basis'] = 'saved source snapshot modification time'
    else:
        result['source_fetched_at'] = result['collected_at']
        result['source_fetched_at_basis'] = 'successful live fetch'
    return result


def save_manifest(manifest, output_path, csv_path=None):
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if csv_path:
        target = Path(csv_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            for partner in manifest['partners']:
                writer.writerow({column: partner.get(column, '') for column in COLUMNS})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', help='Local JSON array downloaded from the official public feed')
    parser.add_argument('--output', default='partners.json')
    parser.add_argument('--csv', help='Optional directory-only five-column CSV; executive and email fields stay blank')
    args = parser.parse_args(argv)
    manifest = discover(args.snapshot)
    save_manifest(manifest, args.output, args.csv)
    print(json.dumps({k: v for k, v in manifest.items() if k not in ('partners', 'duplicate_names')}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
