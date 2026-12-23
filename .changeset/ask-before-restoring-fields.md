---
"migaku-anki-addon": patch
---

When a Migaku note type is missing one of its fields, for example because you deleted it, the add-on no longer adds the field back when Anki starts. That made Anki replace your whole collection at the next sync, which could delete new reviews. The add-on now asks first, and syncs before it adds the field.
