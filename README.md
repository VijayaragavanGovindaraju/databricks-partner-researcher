# Databricks Partner Researcher

Download the entire public Databricks partner directory and research each company's public business details. The final CSV has exactly these columns, in this order:

```text
ceo,company_name,cto,email,website
```

Directory membership comes from the public Databricks JSON feed, never from model guesses, sitemap slugs, or search-result snippets. Companies without verified details still appear in the CSV, with empty cells.

## Quick start (Python 3.11+)

Directory discovery and the batch CLI use only the Python standard library. No pip installation is required for these two commands:

```bash
python3 fetch-all-partners.py --output partners.json
PYTHONPATH=src python3 -m agent.batch --input partners.json --output databricks_partners_full.csv --workers 3
```

Put your credentials in `.env` (see `.env.example`). Keep this file private. `TAVILY_API_KEY` enables targeted web search. `NVIDIA_API_KEY` enables extraction with the project's NVIDIA model; `OPENAI_API_KEY` and the `RESEARCH_LLM_BASE_URL` / `RESEARCH_LLM_MODEL` settings support an alternative OpenAI-compatible service. Web search and model providers can consume credits. No key is needed to download the directory.

Start with `--limit 3` to check research quality and API access. Remove `--limit` to research all companies. The CSV always includes every manifest company, including rows awaiting research.

```bash
# Resume: already researched rows are skipped automatically.
PYTHONPATH=src python3 -m agent.batch --input partners.json --output databricks_partners_full.csv --workers 3
# Retry previous errors, or deliberately refresh all research.
PYTHONPATH=src python3 -m agent.batch --input partners.json --output databricks_partners_full.csv --retry-failed
# Public website contact extraction without search/model calls.
PYTHONPATH=src python3 -m agent.batch --input partners.json --output contacts.csv --no-ai
```

Use Ctrl+C to stop a run. Each completed company is saved atomically, so the same command resumes later. Run only one writer against a particular output file at a time. Prefer the same runner for a resume; Python and Node can normalize some Unicode names differently, causing a small number of rows to be researched again if you switch.

## Node runner (Node 20+)

The native-fetch runner supports the same output and checkpoint format and requires no npm dependencies. Use it when Node has network access in your environment:

```bash
node scripts/research-network.mjs --input partners.json --output databricks_partners_full.csv --workers 4
```

It supports `--limit`, `--no-ai`, `--retry-failed`, and `--refresh`. It checks API access before research. Persistent authentication or quota errors disable only the affected provider: company-owned websites are still visited, and available services continue. Normal rate limits have bounded retries and recovery waits. The summary lists `degraded_services`; each affected row records the missing research capability. Concurrency is bounded; search and model requests have independent pacing. A full directory research run can take substantial time; duration depends on site availability and provider limits.

## LangGraph Studio

Install the project and launch the server from this folder:

```bash
uv run --with 'langgraph-cli[inmem]' langgraph dev
```

The `company_researcher` graph configured in `langgraph.json` runs the new `partner_graph.py` workflow. Input:

```json
{
  "manifest_path": "partners.json",
  "output_path": "databricks_partners_full.csv",
  "workers": 3,
  "max_partners": 0,
  "no_ai": false,
  "retry_failed": false
}
```

`max_partners: 0` means research all companies; a positive number limits NEW research in this invocation. It does not truncate the partner directory. Existing manifests are reused; run discovery again explicitly when you want a fresh directory snapshot. `graph.py` also exports this same graph for compatibility with existing imports.

## Included directory snapshot

The official feed downloaded on 1 December 2026 contains **1,990 listings**, merged into **1,966 unique company names** with all source IDs retained. The cleaned directory manifest provides **1,264 corporate website links** before enrichment. The source bytes are saved in `data/databricks-partners-raw.json`; you can reproduce discovery without network access:

```bash
python3 fetch-all-partners.py --snapshot data/databricks-partners-raw.json --output partners.json --csv databricks_directory.csv
```

`databricks_directory.csv` is the directory-only baseline; CEO, CTO and email cells are empty until research. Use the full CSV and its summary to distinguish researched rows from pending ones.

## Outputs and evidence

- `partners.json`: authoritative deduplicated partner manifest with directory provenance.
- `databricks_partners_full.csv`: the requested five columns, UTF-8 with BOM for Excel.
- `databricks_partners_full.evidence.json`: per-company checkpoints, source URLs, literal evidence excerpts, research timestamps, errors, and missing fields.
- `databricks_partners_full.summary.json`: total/researched/pending counts, field coverage, and the reason for a halted run. A researched row can still have missing fields; check `missing_fields` in the evidence file.

Selected records were independently checked against primary company sources by additional researchers; their evidence is also retained in `data/curated-partners.json`.

The number of directory listings is not the same as the number of unique company names. Duplicate directory entries are merged; the manifest preserves their source IDs. Public listings can change over time. A complete directory export does not mean every CEO, CTO, email, or website can be found.

Names and contact details are accepted only with source support. The researcher prefers company-owned sources and literal role/name quotations. It does not create email addresses from name patterns. A missing CTO may mean the company does not publish that role. A recent fetch does not by itself prove that a source page is current; use evidence dates and review high-impact records. Search results, dynamic websites, inaccessible pages, and ambiguous company identities can leave gaps. Website links listed by Databricks may themselves be outdated or redirected.

## Checks

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
node --test tests/test_network.mjs
```
