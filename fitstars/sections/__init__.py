"""Section modules (recipes, blog, packs).

Contract:
- ``normalise(raw) -> Normalised``: template data + asset specs. ``data`` always has
  ``title``, ``subtitle`` and ``card_image`` (source URL or "").
- ``async sync(run, ...)``: list entries, upsert each item via ``run.upsert`` and set the order.
"""
