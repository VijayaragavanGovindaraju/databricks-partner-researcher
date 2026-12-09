"""Studio entry point for authoritative directory discovery and concurrent research."""
import asyncio
from argparse import Namespace
from pathlib import Path
from typing_extensions import TypedDict

from langgraph.graph import END, START, StateGraph

from agent.batch import load_env, run_batch


class PartnerInput(TypedDict, total=False):
    """Use a saved manifest to resume without downloading the directory again."""

    manifest_path: str
    output_path: str
    workers: int
    max_partners: int
    no_ai: bool
    retry_failed: bool


class PartnerState(PartnerInput, total=False):
    csv_path: str
    summary: dict


def _download_manifest(manifest_path: str) -> None:
    """Call the packaged discovery module without depending on server CWD."""
    from agent.directory import discover, save_manifest
    save_manifest(discover(), Path(manifest_path))


async def discover_partners(state: PartnerState) -> dict:
    """Download the complete public feed, never infer partners from search."""
    manifest = state.get("manifest_path", "partners.json")
    if not Path(manifest).is_file():
        try:
            await asyncio.to_thread(_download_manifest, manifest)
        except Exception as exc:
            raise RuntimeError(f"Directory discovery failed: {exc}") from exc
    return {"manifest_path": manifest}


async def research_partners(state: PartnerState) -> dict:
    """Process all manifest companies with checkpoints and bounded workers."""
    workers = int(state.get("workers", 3))
    limit = int(state.get("max_partners", 0))
    if not 1 <= workers <= 12 or limit < 0:
        raise ValueError("workers must be 1..12 and max_partners must be nonnegative")
    load_env()
    output = state.get("output_path", "databricks_partners_full.csv")
    summary = await run_batch(Namespace(
        input=state["manifest_path"], output=output, checkpoint=None,
        workers=workers, limit=limit, no_ai=state.get("no_ai", False),
        retry_failed=state.get("retry_failed", False), refresh=False,
    ))
    return {"csv_path": str(Path(output).resolve()), "summary": summary}


builder = StateGraph(PartnerState, input=PartnerInput)
builder.add_node("discover_directory", discover_partners)
builder.add_node("research_partners", research_partners)
builder.add_edge(START, "discover_directory")
builder.add_edge("discover_directory", "research_partners")
builder.add_edge("research_partners", END)
graph = builder.compile()
