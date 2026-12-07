"""cbench: reproducible coding-model benchmark pilot."""

__version__ = "0.1.0"

CATEGORIES = {
    "understanding": "Understanding & Communication",
    "generation": "Code Generation",
    "maintenance": "Quality & Maintenance",
    "agentic": "Agentic Programming",
}
CATEGORY_PREFIX = {"U": "understanding", "G": "generation", "M": "maintenance", "A": "agentic"}

UNAVAILABLE = "unavailable"
