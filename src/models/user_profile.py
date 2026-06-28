"""Pydantic models for a user's profile in the meal-plan assistant.

The profile captures everything the agent needs to recommend meal plans:
biometrics (to compute calorie/macro targets), activity level and goal (to
scale those targets), and dietary preferences/allergies/location (to filter and
personalise the foods it suggests).

Design notes
------------
Nullability is driven by what the recommendation engine *requires*:

* **Biometrics + activity** (`age`, `sex`, `height_cm`, `weight_kg`,
  `activity_level`) are **required**. They are the inputs to the Mifflin-St Jeor
  BMR formula and the activity multiplier that produce a calorie target. Without
  them we cannot recommend a plan at all, so onboarding must collect them.
* **`goal`** is required but defaults to ``MAINTAIN_WEIGHT`` — a safe assumption
  if the user never states one.
* **Preferences** (`dietary_restrictions`, `allergies`) default to **empty
  lists**, not null: a new user simply has none yet. Empty list means "no
  restrictions", which is semantically clearer than null.
* **`location`** is **optional/nullable** — it personalises hydration advice
  (climate) and local food availability, but a plan can be produced without it.

Units are metric (cm / kg), matching the per-100 g USDA nutrition database.

Recording "last updated"
------------------------
See ``UserProfile.updated_at`` and the module docstring section in the class.
The short version: store a single timezone-aware UTC timestamp, set it
**server-side on every write** (never trust a client-supplied value), and expose
``touch()`` to refresh it. ``validate_assignment=True`` is enabled so you can
also re-touch automatically after mutating a field.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _utcnow() -> datetime:
    """Timezone-aware current time in UTC (used as the single source of 'now')."""
    return datetime.now(timezone.utc)


class Sex(str, Enum):
    """Biological sex — required because BMR formulas differ by sex.

    This is *biological sex* for the metabolic calculation, intentionally kept
    separate from gender identity (which the app may collect elsewhere).
    """

    MALE = "male"
    FEMALE = "female"


class ActivityLevel(str, Enum):
    """Physical activity level → TDEE multiplier on top of BMR."""

    SEDENTARY = "sedentary"  # little/no exercise
    LIGHTLY_ACTIVE = "lightly_active"  # 1-3 days/week
    MODERATELY_ACTIVE = "moderately_active"  # 3-5 days/week
    VERY_ACTIVE = "very_active"  # 6-7 days/week
    EXTRA_ACTIVE = "extra_active"  # hard training / physical job


class Goal(str, Enum):
    """What the user wants the meal plan to achieve."""

    LOSE_WEIGHT = "lose_weight"
    MAINTAIN_WEIGHT = "maintain_weight"
    GAIN_WEIGHT = "gain_weight"
    BUILD_MUSCLE = "build_muscle"


class DietaryRestriction(str, Enum):
    """Diet patterns the recommender must respect when selecting foods."""

    VEGAN = "vegan"
    VEGETARIAN = "vegetarian"
    PESCATARIAN = "pescatarian"
    HALAL = "halal"
    KOSHER = "kosher"
    GLUTEN_FREE = "gluten_free"
    DAIRY_FREE = "dairy_free"
    KETO = "keto"
    LOW_CARB = "low_carb"
    LOW_SODIUM = "low_sodium"


class Allergen(str, Enum):
    """Allergens to exclude from recommendations.

    Values intentionally match the ``code`` column of the ``allergens`` table in
    ``data/nutrition.db`` so this enum can be joined/filtered against the DB
    directly without a translation layer.
    """

    EGG = "egg"
    FISH = "fish"
    MILK = "milk"
    PEANUT = "peanut"
    SESAME = "sesame"
    SHELLFISH = "shellfish"
    SOY = "soy"
    TREE_NUT = "tree_nut"
    WHEAT_GLUTEN = "wheat_gluten"


class Location(BaseModel):
    """Coarse location for hydration/climate hints and local-food relevance.

    All fields optional — partial location (e.g. just a country, or just a
    timezone) is still useful and better than forcing the user to fill it all.
    """

    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(
        default=None,
        description="ISO 3166-1 alpha-2 code, e.g. 'US', 'NP'.",
        min_length=2,
        max_length=2,
    )
    timezone: str | None = Field(
        default=None,
        description="IANA timezone name, e.g. 'America/New_York'.",
        max_length=64,
    )

    @field_validator("country")
    @classmethod
    def _upper_country(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class UserProfile(BaseModel):
    """A user's biometric + preference profile used to generate meal plans."""

    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=False,
        validate_assignment=True,  # re-validate on field assignment (enables auto-touch)
    )

    # --- Identity ----------------------------------------------------------
    user_id: str = Field(description="Stable unique id for the user (required).")

    # --- Biometrics (required: inputs to the calorie calculation) ----------
    age: int = Field(
        ge=13,
        le=120,
        description="Age in years. 13+ minimum (consumer-app consent threshold).",
    )
    sex: Sex = Field(description="Biological sex, for BMR calculation.")
    height_cm: float = Field(gt=50, lt=275, description="Height in centimetres.")
    weight_kg: float = Field(gt=20, lt=500, description="Body weight in kilograms.")

    # --- Activity & goal ---------------------------------------------------
    activity_level: ActivityLevel = Field(
        description="Activity level, for the TDEE multiplier."
    )
    goal: Goal = Field(
        default=Goal.MAINTAIN_WEIGHT,
        description="Plan objective; defaults to maintaining weight.",
    )
    target_weight_kg: float | None = Field(
        default=None,
        gt=20,
        lt=500,
        description="Optional goal weight; relevant for lose/gain goals.",
    )

    # --- Preferences (default empty: a new user simply has none) -----------
    dietary_restrictions: list[DietaryRestriction] = Field(
        default_factory=list,
        description="Diet patterns to respect (vegan, halal, …). Empty = none.",
    )
    allergies: list[Allergen] = Field(
        default_factory=list,
        description="Allergens to exclude. Empty = none. Aligned to the DB codes.",
    )

    # --- Optional context --------------------------------------------------
    location: Location | None = Field(
        default=None,
        description="Optional; personalises hydration and local-food relevance.",
    )

    # --- Bookkeeping -------------------------------------------------------
    updated_at: datetime = Field(
        default_factory=_utcnow,
        description=(
            "When the profile/preferences were last changed. Timezone-aware UTC. "
            "Set server-side on every write; do not trust client values."
        ),
    )

    # --- Validators --------------------------------------------------------
    @field_validator("dietary_restrictions", "allergies")
    @classmethod
    def _dedupe_preserve_order(cls, values: list) -> list:
        """Drop duplicates while keeping first-seen order (sets lose order)."""
        seen: set = set()
        out: list = []
        for v in values:
            if v not in seen:
                seen.add(v)
                out.append(v)
        return out

    @field_validator("updated_at")
    @classmethod
    def _ensure_utc(cls, v: datetime) -> datetime:
        """Reject naive datetimes; normalise everything to UTC."""
        if v.tzinfo is None:
            raise ValueError("updated_at must be timezone-aware (UTC).")
        return v.astimezone(timezone.utc)

    # --- Helpers -----------------------------------------------------------
    def touch(self) -> None:
        """Stamp ``updated_at`` with the current UTC time.

        Call this whenever the profile is persisted after a change. With
        ``validate_assignment=True`` the assignment is re-validated through
        ``_ensure_utc``.
        """
        self.updated_at = _utcnow()

    @property
    def bmi(self) -> float:
        """Body Mass Index (kg/m²) — convenience for the recommendation logic."""
        height_m = self.height_cm / 100
        return round(self.weight_kg / (height_m * height_m), 1)
