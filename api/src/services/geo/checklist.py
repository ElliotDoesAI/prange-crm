"""Checks for a public business listing and its website."""

GEO_CHECKLIST = {
    "pillars": [
        {
            "pillar": "Contact information",
            "a_looks_like": "The public name, address and contact number match the official listing.",
        },
        {
            "pillar": "Services",
            "a_looks_like": "The website describes the services and locations the business serves.",
        },
    ],
    "levers": [
        {
            "name": "Citations",
            "detail": "Report which public sources mention the business in captured search results.",
        },
    ],
}
