"""Backward-compatible graph import for the complete partner workflow.

Directory enumeration and batch research are implemented in partner_graph;
search-result snippets must never define directory membership.
"""
from agent.partner_graph import graph

__all__ = ["graph"]
