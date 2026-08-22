"""ScratchForge: a minimal orchestrator-executor agent harness.

One main thread runs the Orchestrator loop. It plans a goal into scoped task
briefs, dispatches them onto a pool of Executor threads, and is notified back
through a result queue as each executor finishes. See DESIGN.md.
"""

__version__ = "0.1.0"
