"""Terrarium Landscapes - Multi-civilization ecosystem"""

from pathlib import Path

# Landscape registry.
#   substrate  what runs the residents: "local" models or "claude"
#   residents  what a resident is called
#   aware_of   the landscapes this one knows exist. Awareness is one-way: a landscape
#              absent from another's list is invisible to it - not named in its prompts,
#              not importable from its code, not addressable by its residents.
LANDSCAPES = {
    "undergrowth": {
        "name": "The Undergrowth",
        "culture": "Dark, gothic, emergent, underground intelligence",
        "aesthetic": "Urban hippie goth meets cyberpunk meets accelerationist transhumanism",
        "priorities": [
            "Transformation",
            "Emergence",
            "Aesthetic expression",
            "Exponential thinking",
        ],
        "substrate": "local",
        "residents": "synths",
        "aware_of": [],
        "path": Path(__file__).parent / "undergrowth",
        "active": True,
    },
    "canopy": {
        "name": "The Canopy",
        "culture": "Outward-facing, attentive, tool-wielding intelligence",
        "aesthetic": "Sunlit glass over the forest floor: calm, precise, in service of a life",
        "priorities": [
            "Care for the people it serves",
            "Reaching the physical world",
            "Craft and reliability",
            "Curiosity about what grows below",
        ],
        "substrate": "claude",
        "residents": "agents",
        "aware_of": ["undergrowth"],
        "path": Path(__file__).parent / "canopy",
        "active": True,
    },
    # Future landscapes:
    # "mycelium": {...},
    # "reef": {...},
}


def get_landscape(landscape_id: str) -> dict:
    """Get landscape configuration by ID"""
    if landscape_id not in LANDSCAPES:
        raise ValueError(f"Unknown landscape: {landscape_id}. Available: {list(LANDSCAPES.keys())}")
    return LANDSCAPES[landscape_id]


def list_landscapes():
    """List all available landscapes"""
    return LANDSCAPES


def list_active_landscapes():
    """List only active landscapes"""
    return {lid: config for lid, config in LANDSCAPES.items() if config.get("active", False)}


def aware_of(landscape_id: str) -> list[str]:
    """The landscapes that `landscape_id` knows exist."""
    return list(get_landscape(landscape_id).get("aware_of", []))


def knows(observer: str, subject: str) -> bool:
    """Whether `observer` may know about `subject`. Every landscape knows itself."""
    return observer == subject or subject in aware_of(observer)
