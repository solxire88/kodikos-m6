# ADR 0009: English and Arabic with right-to-left layout from day one

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

Farm staff in Algeria will ignore an English-only app; Arabic adds work to every screen (brief §3.6).

## Decision

Modern Standard Arabic and English, switchable per user. ICU messages (FormatJS) because Arabic has six plural forms. CSS logical properties; direction icons mirrored; numbers, tag IDs and time axes isolated LTR. APIs return message keys + params; generated text is templated, not translated by the LLM. Fonts bundled locally. Western digits, Gregorian calendar, Africa/Algiers time zone by default.

## Rejected alternative

Translate later: retrofitting RTL costs more than building it in. Letting the LLM translate alert text: the two languages would diverge.

## Consequences

Every UI PR needs screenshots in both directions. French later is just another message file. Translations need a native-speaker review.
