# Theorem file format (one JSON file per theorem)

Path: theorems/<tier>/<id>.json, e.g. theorems/A/A02.json

{
  "id": "A02",                       // tier letter + two digits
  "tier": "A",                       // A famous | B fresh olympiad | C fresh research | D disguised
  "label": "Redei's theorem",        // internal only, NEVER shown to a model
  "statement": "...",                // self-contained statement in neutral notation, no theorem name, no author, no hint of the method (Markdown + LaTeX $...$ allowed)
  "statement_source": "https://...", // where the statement comes from
  "human_proof": "...",              // the human proof text, faithful to the source (Markdown + LaTeX). Proof body only.
  "human_proof_source": {
    "url": "https://...",
    "author": "who wrote this proof (person, Wikipedia contributors, official jury...)",
    "licence": "e.g. CC BY-SA 4.0 | CC BY 4.0 | arXiv non-exclusive | all rights reserved",
    "verbatim": true,                // false if retyped/condensed; then say how in notes
    "retrieved": "2026-12-03"
  },
  "first_published": "YYYY-MM-DD",   // date the problem/result first appeared publicly (needed for B and C)
  "recognition_key": {               // used to grade the recall probe; never shown to the prover
    "names": ["Redei's theorem", "..."],
    "people": ["Laszlo Redei"],
    "year": "1934"
  },
  "central_idea": "one sentence: the key idea of the human proof",
  "ai_involvement": "none known | <details>",  // B and C must be 'none known'
  "disguise_of": null,               // D only: id of the Tier A theorem
  "notes": "anything a checker should know"
}
