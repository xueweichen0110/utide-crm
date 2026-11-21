"""Exact email-domain mappings supported by first-party public sources.

Only documented pairs belong here; the shipped example is a placeholder.
"""
VERIFIED_DOMAINS = {
    'examplebio.com': {
        'company': 'Example Bio',
        'aliases': ['Example Bio', 'Example Biolabs'],
        'website': 'https://www.examplebio.com/',
        'source_url': 'https://www.examplebio.com/contact/',
    },
}


def verified_company(address):
    return VERIFIED_DOMAINS.get(address.lower().rpartition('@')[2])
