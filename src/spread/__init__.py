"""Public scalar spread API; importing this package has no I/O side effects."""
from .core import (
    COMPONENTS, calculate_costs, cost_decomposition, fixed_fee_gap_bound,
    fixed_fee_scenarios, make_quotes,
)

__all__ = ["COMPONENTS", "calculate_costs", "cost_decomposition",
           "fixed_fee_gap_bound", "fixed_fee_scenarios", "make_quotes"]
