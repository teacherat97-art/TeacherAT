# TeacherAT Curriculum Content Workspace Schema

## Purpose
This workspace isolates curriculum content from the TeacherAT application so Lesson Content, Educational Tool, and Educational Games can be developed and reviewed without modifying Flask/PostgreSQL/runtime code.

## Structure
Each grade (`3AP`, `4AP`, `5AP`, `1MS`, `2MS`, `3MS`, `4MS`) contains:
- `index.json`: canonical lesson metadata and traceability.
- `lessons/<lesson_id>.json`: refined canonical Lesson Content, preserving curriculum identity and traceability back to the source site.
- `tools/<lesson_id>.json`: refined Educational Tool payload for guided independent self-study, preserving the canonical lesson identity.
- `games/<lesson_id>.json`: refined Educational Games lesson-set payload aligned to the same canonical lesson identity.

## Canonical identity
`lesson_id` is the primary identity. Do not match or merge lessons by title alone. A valid workspace lesson has one Lesson Content payload, one Tool payload, and one Games payload with the same lesson ID.

## Metadata
Each grade index records grade/term/unit-or-sequence/real section/order, relative workspace files, original source paths, and SHA-256 fingerprints. Source paths and hashes are traceability metadata only and must never be rendered to students.

## Sections
Only sections present in the canonical Lesson Content index are preserved. Sequence is not converted into Section.

## Editing later
When developing content later, keep `lesson_id`, canonical title, grade, term, unit/sequence, section boundary, and lesson order stable unless the curriculum reference explicitly changes them. Modify the educational payloads only. Re-run validation before re-integration.

## Re-integration principle
Re-integration should replace content deterministically by `lesson_id` and use each index entry's `source` metadata to locate the original runtime container.


## Final refinement layer (v2)

The final workspace preserves `grade_id + lesson_id` as the safe identity key.

Pedagogical roles:
- `lessons/` = core classroom lesson, presented as a complete lesson rather than a teacher script.
- `tools/` = independent guided self-study with discovery, practice, feedback and self-check.
- `games/` = reinforcement and mastery using the same lesson target in game interactions.

Grade indexes retain `original_content_hashes` and contain updated `content_hashes` after refinement.

Arabic support is metadata/content support only. TTS fields remain English-only. Middle-school reading texts receive Arabic translations, and 4MS core structure/model examples receive Arabic translations.

The future website integration must preserve the navigation requirement:
`Grade → Term → English → Unit/Sequence → real Section if any → Lesson`.


## V3 Master-validated defect closure

This release was re-audited against the seven final Master References. Canonical IDs, order and hierarchy remain stable. Reading/listening dependencies are self-contained, TTS is hardened, game metadata is canonicalized, and generic self-study checks are made lesson-specific. `VISUAL_SUPPORT_REQUIREMENTS.json` lists objectives that still require real visual aids during website integration; no placeholder images or fake URLs are included.
