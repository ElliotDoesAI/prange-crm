from __future__ import annotations
from typing import Any
from src.services import funnel_blocks as blocks

TIERS = [{"key": "hot", "min": 20}, {"key": "warm", "min": 10}, {"key": "cold", "min": 0}]


def _theme(primary: str, font: str = "inter") -> dict:
    return {
        "v": 2,
        "colors": {
            "primary": primary,
            "bg": "#fafafa",
            "text": "#0f172a",
            "button_text": "#fafafa",
        },
        "font": font,
        "logo_url": None,
        "radius": "lg",
    }


def _page(key: str, name: str, block_specs: list[tuple[str, dict]], **settings: Any) -> dict:
    out = [{"id": f"{key}-b{i}", "type": t, "props": p} for i, (t, p) in enumerate(block_specs)]
    s = {"show_progress": True, "show_back": True, "next_label": "Continue"}
    s.update(settings)
    return {"v": 2, "name": name, "key": key, "blocks": out, "settings": s}


def _opts(*pairs: tuple[str, str]) -> list[dict]:
    return [{"value": v, "label": lbl} for v, lbl in pairs]


def _capture(key: str = "capture", headline: str = "Get your free quote") -> dict:
    return _page(
        key,
        "Contact",
        [
            ("headline", {"text": headline}),
            ("text_input", {"label": "First name", "contact_field": "first_name"}),
            ("email_input", {"label": "Email", "contact_field": "email"}),
            ("phone_input", {"label": "Phone", "contact_field": "phone"}),
            ("button", {"label": "Get my quote", "action": "submit"}),
        ],
        next_label="Get my quote",
    )


def _booking_end(slug: str, headline: str = "Book your visit") -> dict:
    return _page(
        "ending", "Book", [("headline", {"text": headline}), ("calendar", {"calendar_slug": slug})]
    )


def _thankyou_end(headline: str, body: str) -> dict:
    return _page(
        "ending",
        "Thank you",
        [("thank_you", {"headline": headline, "body": body, "confetti": True})],
    )


def _redirect_end(url: str) -> dict:
    return _page("ending", "Redirect", [("redirect", {"url": url})])


def _lawn_quote() -> dict:
    return {
        "key": "lawn-quote",
        "name": "Lawn Care Instant Quote",
        "vertical": "lawn",
        "theme": _theme("#16a34a"),
        "tiers": TIERS,
        "ending": "booking",
        "steps": [
            _page(
                "service",
                "Service",
                [
                    ("headline", {"text": "What can we help with?"}),
                    (
                        "choice",
                        {
                            "key": "service",
                            "options": _opts(
                                ("mow", "Mowing"),
                                ("fertilize", "Fertilizing / weed control"),
                                ("cleanup", "Yard cleanup"),
                                ("full", "Full-service lawn care"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "lot_size",
                "Lot size",
                [
                    ("headline", {"text": "How big is your yard?"}),
                    (
                        "choice",
                        {
                            "key": "lot_size",
                            "options": _opts(
                                ("small", "Small (under 5,000 sq ft)"),
                                ("medium", "Medium (5,000-10,000)"),
                                ("large", "Large (10,000-20,000)"),
                                ("huge", "Estate (20,000+)"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "frequency",
                "Frequency",
                [
                    ("headline", {"text": "How often do you want service?"}),
                    (
                        "choice",
                        {
                            "key": "frequency",
                            "options": _opts(
                                ("weekly", "Weekly"),
                                ("biweekly", "Every 2 weeks"),
                                ("monthly", "Monthly"),
                                ("one_time", "One time"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "timeline",
                "Timeline",
                [
                    ("headline", {"text": "When do you want to start?"}),
                    (
                        "choice",
                        {
                            "key": "timeline",
                            "options": _opts(
                                ("asap", "As soon as possible"),
                                ("this_month", "This month"),
                                ("just_looking", "Just comparing prices"),
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get your free lawn quote"),
            _booking_end("lawn-consult", "Book your free on-site estimate"),
        ],
        "rules": [
            {
                "from": "lot_size",
                "condition": {"op": "eq", "value": "large"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "lot_size",
                "condition": {"op": "eq", "value": "huge"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "frequency",
                "condition": {"op": "eq", "value": "weekly"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "frequency",
                "condition": {"op": "eq", "value": "biweekly"},
                "action": "set_score",
                "score_delta": 8,
            },
            {
                "from": "timeline",
                "condition": {"op": "eq", "value": "asap"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "timeline",
                "condition": {"op": "eq", "value": "just_looking"},
                "action": "disqualify",
            },
            {
                "from": "timeline",
                "condition": {
                    "all": [
                        {"step_key": "lot_size", "op": "in", "value": ["large", "huge"]},
                        {"step_key": "frequency", "op": "in", "value": ["weekly", "biweekly"]},
                    ]
                },
                "action": "tag",
                "meta": {"tag": "premium-lawn"},
            },
        ],
    }


def _roofing_estimate() -> dict:
    return {
        "key": "roofing-estimate",
        "name": "Roofing Estimate",
        "vertical": "roofing",
        "theme": _theme("#b45309", "space-grotesk"),
        "tiers": TIERS,
        "ending": "booking",
        "steps": [
            _page(
                "need",
                "Need",
                [
                    ("headline", {"text": "What do you need?"}),
                    (
                        "choice",
                        {
                            "key": "need",
                            "options": _opts(
                                ("repair", "Repair a leak"),
                                ("replace", "Full roof replacement"),
                                ("inspect", "Inspection"),
                                ("quote", "Just a quote"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "roof_age",
                "Roof age",
                [
                    ("headline", {"text": "How old is your roof?"}),
                    (
                        "choice",
                        {
                            "key": "roof_age",
                            "options": _opts(
                                ("under_5", "Under 5 years"),
                                ("5_15", "5-15 years"),
                                ("over_15", "Over 15 years"),
                                ("unknown", "Not sure"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "damage",
                "Damage",
                [
                    ("headline", {"text": "Any current issues? (select all)"}),
                    (
                        "multi_choice",
                        {
                            "key": "damage",
                            "options": _opts(
                                ("leak", "Active leak"),
                                ("missing", "Missing shingles"),
                                ("storm", "Storm damage"),
                                ("none", "No visible issues"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "insurance",
                "Insurance",
                [
                    ("headline", {"text": "Filing an insurance claim?"}),
                    (
                        "choice",
                        {
                            "key": "insurance",
                            "options": _opts(
                                ("yes", "Yes"), ("no", "No"), ("maybe", "Maybe / not sure")
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get your roofing estimate"),
            _booking_end("roof-inspection", "Book your free roof inspection"),
        ],
        "rules": [
            {
                "from": "need",
                "condition": {"op": "eq", "value": "replace"},
                "action": "set_score",
                "score_delta": 20,
            },
            {
                "from": "need",
                "condition": {"op": "eq", "value": "repair"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "roof_age",
                "condition": {"op": "eq", "value": "over_15"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "damage",
                "condition": {"op": "eq", "value": "leak"},
                "action": "set_score",
                "score_delta": 12,
            },
            {
                "from": "damage",
                "condition": {"op": "eq", "value": "storm"},
                "action": "tag",
                "meta": {"tag": "storm-damage"},
            },
            {
                "from": "insurance",
                "condition": {
                    "any": [
                        {"step_key": "damage", "op": "eq", "value": "leak"},
                        {
                            "all": [
                                {"step_key": "need", "op": "eq", "value": "replace"},
                                {"step_key": "roof_age", "op": "eq", "value": "over_15"},
                            ]
                        },
                    ]
                },
                "action": "tag",
                "meta": {"tag": "urgent-roof"},
            },
            {"from": "need", "condition": {"op": "eq", "value": "quote"}, "action": "disqualify"},
        ],
    }


def _hvac_tuneup() -> dict:
    return {
        "key": "hvac-tuneup",
        "name": "HVAC Tune-Up",
        "vertical": "hvac",
        "theme": _theme("#2563eb"),
        "tiers": TIERS,
        "ending": "thank_you",
        "steps": [
            _page(
                "system",
                "System",
                [
                    ("headline", {"text": "What system needs attention?"}),
                    (
                        "choice",
                        {
                            "key": "system",
                            "options": _opts(
                                ("ac", "Air conditioning"),
                                ("heat", "Heating / furnace"),
                                ("both", "Both"),
                                ("install", "New install"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "issue",
                "Issue",
                [
                    ("headline", {"text": "What's happening?"}),
                    (
                        "choice",
                        {
                            "key": "issue",
                            "options": _opts(
                                ("not_working", "Not working at all"),
                                ("weak", "Weak airflow / not cold-hot enough"),
                                ("noise", "Strange noises"),
                                ("maintenance", "Routine maintenance"),
                                ("browsing", "Just researching"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "age",
                "Age",
                [
                    ("headline", {"text": "How old is the unit?"}),
                    (
                        "choice",
                        {
                            "key": "age",
                            "options": _opts(
                                ("new", "Under 5 years"),
                                ("mid", "5-12 years"),
                                ("old", "Over 12 years"),
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get your tune-up scheduled"),
            _thankyou_end(
                "You're all set!", "A technician will call to confirm your tune-up time."
            ),
        ],
        "rules": [
            {
                "from": "system",
                "condition": {"op": "eq", "value": "install"},
                "action": "set_score",
                "score_delta": 20,
            },
            {
                "from": "issue",
                "condition": {"op": "eq", "value": "not_working"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "issue",
                "condition": {"op": "eq", "value": "maintenance"},
                "action": "set_score",
                "score_delta": 5,
            },
            {
                "from": "age",
                "condition": {"op": "eq", "value": "old"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "age",
                "condition": {
                    "all": [
                        {"step_key": "issue", "op": "eq", "value": "not_working"},
                        {"step_key": "age", "op": "eq", "value": "old"},
                    ]
                },
                "action": "tag",
                "meta": {"tag": "replacement-candidate"},
            },
            {
                "from": "issue",
                "condition": {"op": "eq", "value": "noise"},
                "action": "tag",
                "meta": {"tag": "diagnostic"},
            },
            {
                "from": "issue",
                "condition": {"op": "eq", "value": "browsing"},
                "action": "disqualify",
            },
        ],
    }


def _plumbing_emergency() -> dict:
    return {
        "key": "plumbing-emergency",
        "name": "Plumbing Emergency",
        "vertical": "plumbing",
        "theme": _theme("#b91c1c"),
        "tiers": TIERS,
        "ending": "redirect",
        "steps": [
            _page(
                "problem",
                "Problem",
                [
                    ("headline", {"text": "What's the problem?"}),
                    (
                        "choice",
                        {
                            "key": "problem",
                            "options": _opts(
                                ("burst", "Burst pipe / flooding"),
                                ("clog", "Clogged drain"),
                                ("water_heater", "Water heater"),
                                ("faucet", "Faucet / fixture"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "severity",
                "Severity",
                [
                    ("headline", {"text": "How urgent is it?"}),
                    (
                        "choice",
                        {
                            "key": "severity",
                            "options": _opts(
                                ("active", "Active flooding right now"),
                                ("today", "Need someone today"),
                                ("soon", "Within a few days"),
                                ("quote", "Just pricing it out"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "location",
                "Location",
                [
                    ("headline", {"text": "Where is it?"}),
                    (
                        "choice",
                        {
                            "key": "location",
                            "options": _opts(
                                ("kitchen", "Kitchen"),
                                ("bathroom", "Bathroom"),
                                ("basement", "Basement"),
                                ("other", "Somewhere else"),
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get help fast"),
            _redirect_end("tel:+18005550123"),
        ],
        "rules": [
            {
                "from": "problem",
                "condition": {"op": "eq", "value": "burst"},
                "action": "set_score",
                "score_delta": 20,
            },
            {
                "from": "problem",
                "condition": {"op": "eq", "value": "water_heater"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "active"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "today"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "quote"},
                "action": "disqualify",
            },
            {
                "from": "location",
                "condition": {
                    "any": [
                        {"step_key": "problem", "op": "eq", "value": "burst"},
                        {"step_key": "severity", "op": "eq", "value": "active"},
                    ]
                },
                "action": "tag",
                "meta": {"tag": "emergency"},
            },
        ],
    }


def _cleaning_recurring() -> dict:
    return {
        "key": "cleaning-recurring",
        "name": "Recurring House Cleaning",
        "vertical": "cleaning",
        "theme": _theme("#0891b2", "manrope"),
        "tiers": TIERS,
        "ending": "thank_you",
        "steps": [
            _page(
                "home_size",
                "Home size",
                [
                    ("headline", {"text": "How big is your home?"}),
                    (
                        "choice",
                        {
                            "key": "home_size",
                            "options": _opts(
                                ("studio", "Studio / 1 bed"),
                                ("2_3", "2-3 bedrooms"),
                                ("4_plus", "4+ bedrooms"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "cadence",
                "Cadence",
                [
                    ("headline", {"text": "How often?"}),
                    (
                        "choice",
                        {
                            "key": "cadence",
                            "options": _opts(
                                ("weekly", "Weekly"),
                                ("biweekly", "Every 2 weeks"),
                                ("monthly", "Monthly"),
                                ("one_time", "One-time deep clean"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "extras",
                "Extras",
                [
                    ("headline", {"text": "Any add-ons? (select all)"}),
                    (
                        "multi_choice",
                        {
                            "key": "extras",
                            "options": _opts(
                                ("fridge", "Inside fridge"),
                                ("oven", "Inside oven"),
                                ("windows", "Interior windows"),
                                ("laundry", "Laundry"),
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get your cleaning quote"),
            _thankyou_end("Thanks!", "We'll email your custom cleaning quote within the hour."),
        ],
        "rules": [
            {
                "from": "home_size",
                "condition": {"op": "eq", "value": "4_plus"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "cadence",
                "condition": {"op": "eq", "value": "weekly"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "cadence",
                "condition": {"op": "eq", "value": "biweekly"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "cadence",
                "condition": {"op": "eq", "value": "one_time"},
                "action": "disqualify",
            },
            {
                "from": "extras",
                "condition": {"op": "in", "value": ["fridge", "oven", "windows", "laundry"]},
                "action": "set_score",
                "score_delta": 5,
            },
            {
                "from": "cadence",
                "condition": {
                    "all": [
                        {"step_key": "home_size", "op": "eq", "value": "4_plus"},
                        {"step_key": "cadence", "op": "in", "value": ["weekly", "biweekly"]},
                    ]
                },
                "action": "tag",
                "meta": {"tag": "recurring-premium"},
            },
        ],
    }


def _pest_control() -> dict:
    return {
        "key": "pest-control",
        "name": "Pest Control",
        "vertical": "pest",
        "theme": _theme("#65a30d"),
        "tiers": TIERS,
        "ending": "redirect",
        "steps": [
            _page(
                "pest",
                "Pest",
                [
                    ("headline", {"text": "What are you dealing with?"}),
                    (
                        "choice",
                        {
                            "key": "pest",
                            "options": _opts(
                                ("roaches", "Roaches"),
                                ("rodents", "Mice / rats"),
                                ("termites", "Termites"),
                                ("ants", "Ants / general"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "severity",
                "Severity",
                [
                    ("headline", {"text": "How bad is it?"}),
                    (
                        "choice",
                        {
                            "key": "severity",
                            "options": _opts(
                                ("infestation", "Full infestation"),
                                ("recurring", "Keeps coming back"),
                                ("spotted", "Just started seeing them"),
                                ("prevent", "Prevention only"),
                            ),
                        },
                    ),
                ],
            ),
            _page(
                "property_type",
                "Property",
                [
                    ("headline", {"text": "What type of property?"}),
                    (
                        "choice",
                        {
                            "key": "property_type",
                            "options": _opts(
                                ("home", "Home"), ("rental", "Rental"), ("business", "Business")
                            ),
                        },
                    ),
                ],
            ),
            _capture(headline="Get your pest-control quote"),
            _redirect_end("https://example.com/thank-you"),
        ],
        "rules": [
            {
                "from": "pest",
                "condition": {"op": "eq", "value": "termites"},
                "action": "set_score",
                "score_delta": 20,
            },
            {
                "from": "pest",
                "condition": {"op": "eq", "value": "rodents"},
                "action": "set_score",
                "score_delta": 12,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "infestation"},
                "action": "set_score",
                "score_delta": 15,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "recurring"},
                "action": "set_score",
                "score_delta": 10,
            },
            {
                "from": "severity",
                "condition": {"op": "eq", "value": "prevent"},
                "action": "disqualify",
            },
            {
                "from": "property_type",
                "condition": {
                    "any": [
                        {"step_key": "pest", "op": "eq", "value": "termites"},
                        {"step_key": "severity", "op": "eq", "value": "infestation"},
                    ]
                },
                "action": "tag",
                "meta": {"tag": "high-ticket"},
            },
        ],
    }


_BUILDERS = (
    _lawn_quote,
    _roofing_estimate,
    _hvac_tuneup,
    _plumbing_emergency,
    _cleaning_recurring,
    _pest_control,
)
TEMPLATES: dict[str, dict] = {b()["key"]: b() for b in _BUILDERS}


def list_templates() -> list[dict]:
    return [
        {
            "key": t["key"],
            "name": t["name"],
            "vertical": t["vertical"],
            "ending": t["ending"],
            "step_count": len(t["steps"]),
            "theme": t["theme"],
        }
        for t in TEMPLATES.values()
    ]


def get_template(key: str) -> dict | None:
    return TEMPLATES.get(key)


def validate_template(spec: dict) -> list[str]:
    errors: list[str] = []
    step_keys = {s.get("key") for s in spec.get("steps") or []}
    for s in spec.get("steps") or []:
        for e in blocks.validate_page(s):
            errors.append(f"[{spec.get('key')}/{s.get('key')}] {e}")
    for i, r in enumerate(spec.get("rules") or []):
        frm = r.get("from")
        if frm is not None and frm not in step_keys:
            errors.append(f"[{spec.get('key')}] rule {i} from-key {frm!r} not a step key")
        tgt = r.get("target")
        if tgt is not None and tgt not in step_keys:
            errors.append(f"[{spec.get('key')}] rule {i} target-key {tgt!r} not a step key")
    return errors
