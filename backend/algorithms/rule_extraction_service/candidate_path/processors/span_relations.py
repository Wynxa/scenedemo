"""Inclusive span relations, shared by training and post-hoc diagnostics.

Operators work on Python integers and broadcastable torch tensors alike.
Relations are symmetric and multi-label; self loops are added separately.
"""

RELATIONS = ('same_start', 'same_end', 'contain', 'partial_overlap', 'adjacent')
LEGACY_RELATIONS = ('share_start', 'share_end', 'containment', 'partial_overlap', 'adjacent')


def relation_flags(left_start, left_end, right_start, right_end):
    contains = ((left_start <= right_start) & (right_end <= left_end)) | (
        (right_start <= left_start) & (left_end <= right_end))
    overlap = (left_start <= right_end) & (right_start <= left_end)
    return (left_start == right_start, left_end == right_end, contains,
            overlap & (contains == False),  # also works for Python bools
            (left_end + 1 == right_start) | (right_end + 1 == left_start))


def relation_types(left, right, legacy=False):
    names = LEGACY_RELATIONS if legacy else RELATIONS
    return [name for name, active in zip(names, relation_flags(
        left['start'], left['end'], right['start'], right['end'])) if active]
