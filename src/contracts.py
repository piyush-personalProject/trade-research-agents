"""Typed contracts passed between agents.

Research agents each emit a :class:`ResearchBrief`; the Trading Analyst consumes
those briefs and emits a :class:`TradeDecision`. The models are wired into the
tasks through CrewAI's ``output_pydantic``, so the hand-off between agents is a
structured, machine-checkable object instead of free text.
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Stance = Literal["bullish", "bearish", "neutral"]


class ResearchBrief(BaseModel):
    """Contract each research agent produces for the Trading Analyst."""

    symbol: str = Field(..., description="Ticker symbol under analysis")
    analyst: str = Field(..., description="Research specialty/role producing this brief")
    stance: Stance = Field(..., description="Directional bias of the analysis")
    confidence: float = Field(
        default=0.5, ge=0.0, le=1.0, description="Confidence in the stance (0 to 1)"
    )
    thesis: str = Field(..., description="One-line investment thesis")
    rationale: str = Field(..., description="Supporting reasoning and analysis")
    evidence: List[str] = Field(
        default_factory=list, description="Key data points or facts cited"
    )
    risks: List[str] = Field(
        default_factory=list, description="Risks or caveats to the thesis"
    )
    entry_zone: Optional[str] = Field(default=None, description="Suggested entry price zone, if any")
    stop_loss: Optional[str] = Field(default=None, description="Suggested stop-loss level, if any")
    price_target: Optional[str] = Field(default=None, description="Price target, if any")


class TradeDecision(BaseModel):
    """Contract the Trading Analyst produces as the final result."""

    symbol: str = Field(..., description="Ticker symbol under analysis")
    recommendation: Literal["buy", "sell", "hold"] = Field(
        ..., description="Final trade recommendation"
    )
    relied_on_researcher: str = Field(
        ..., description="Which researcher's brief was relied on, and why"
    )
    reasoning: str = Field(
        ...,
        description=(
            "Reason the order was or was not placed, with supporting live "
            "price/position/account evidence"
        ),
    )
    order_id: Optional[int] = Field(default=None, description="Order id, if an order was submitted")
    side: Optional[Literal["BUY", "SELL"]] = Field(default=None, description="Order side, if submitted")
    quantity: Optional[int] = Field(default=None, description="Order quantity, if submitted")
    price: Optional[float] = Field(default=None, description="Order price, if submitted")
    risk_assessment: str = Field(..., description="Risk assessment of the decision")
