"""Descriptive identities come from the shared dictionary, not IC evidence."""


def load_identities(dictionary):
    return {
        term: {field: dictionary['ingredients'][identity][field]
               for field in ('name', 'category', 'description', 'source_url')}
        for term, identity in dictionary['aliases'].items()
        if dictionary['ingredients'][identity]['source_url']
    }
