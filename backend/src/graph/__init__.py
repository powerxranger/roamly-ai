from src.graph.state import TripState, initial_state


def __getattr__(name: str):
    if name in ("build_graph", "get_travel_graph"):
        from src.graph.workflow import build_graph, get_travel_graph

        return locals()[name]
    if name in ("run_travel_agent", "stream_travel_agent"):
        from src.graph.runner import run_travel_agent, stream_travel_agent

        return locals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "TripState",
    "run_travel_agent",
    "stream_travel_agent",
    "build_graph",
    "get_travel_graph",
    "initial_state",
]
