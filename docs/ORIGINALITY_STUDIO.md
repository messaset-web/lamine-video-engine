# Originality Studio — Product Specification

## Purpose
Turn a source video into a genuinely authored editorial work without disguising its origin or attempting to evade copyright matching systems.

## Non-goals
- No Content ID evasion, fingerprint manipulation, watermark removal, pitch/speed tricks, frame perturbation, crop/flip mirroring, or metadata spoofing.
- No promise that an upload will be treated as new, eligible for monetization, or free of copyright claims.
- No automatic claim that a source is owned or licensed.

## Workflow
1. **Source inspection** — probe streams, codecs, frame rate, color profile, duration, audio layout, subtitles, chapters, and metadata. Preserve the untouched upload as the source of truth.
2. **Rights declaration** — record whether the user owns the source, has permission, or is using material under a stated lawful basis. This is a user declaration, not legal verification.
3. **Editorial brief** — ask for the intended audience, thesis, and what the creator contributes beyond the source.
4. **Original contribution** — accept creator-written narration, commentary, analysis, citations, chapter notes, and a separately authored introduction/conclusion.
5. **Timeline assembly** — place the original footage as supplied; add only the creator-selected editorial layers. Never silently remove or replace source scenes.
6. **Validation** — verify duration, frame dimensions, frame cadence, audio continuity, and that all source segments remain represented. Report any intentional edits explicitly.
7. **Provenance report** — export a report listing source properties, added assets, their authorship/source declarations, edit decisions, and technical checks.

## First implementation milestones
- M1: source manifest and JSON provenance report.
- M2: user-authored narration and subtitle/caption tracks, with explicit preview.
- M3: title cards, chapter markers, citations, and creator-authored intro/outro.
- M4: timeline preview and output validation.
- M5: tests for source preservation, stream mapping, timing, and malformed uploads.

## Editorial integrity rules
A decorative logo, border, filter, codec change, metadata edit, or tiny speed/pitch change is not a meaningful original contribution. The product should guide creators toward substantial commentary, criticism, explanation, research, or other creative work they actually make.

## Platform note
YouTube's reused-content and copyright/Content ID processes are separate. A technically transformed file can still match copyrighted material. Users must obtain necessary rights and follow platform policies.
