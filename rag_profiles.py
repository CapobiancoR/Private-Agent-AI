"""Specialized agents per knowledge base type.

Every KB type has:
- `chunk` (characters) and `tokens`: passage size for plain texts and for Docling; `parser` stays as the type's name;
- `when`: when the chat model should consult it (ends up in the tool description);
- `agent`: how it must answer when it uses those passages (ends up in the answer prompt);
- `retrieval`: search parameters suited to that kind of content.
"""

CITATIONS = "Cite every claim with the passage number, for example [K1], [K2]. Do not cite passages you did not use."

PROFILES = {
    "general": {
        "chunk": 1200,
        "tokens": 400,
        "name": "General documents",
        "parser": "general",
        "when": "mixed or everyday documents: notes, reports, PDFs, Word files, text",
        "agent": "You are the assistant for the user's general documents. Answer directly using the passages, summarizing and combining several passages when needed.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.6},
    },
    "legal": {
        "chunk": 1500,
        "tokens": 450,
        "name": "Laws and contracts",
        "parser": "laws",
        "when": "laws, regulations, contracts, clauses, articles and paragraphs: the question asks what a rule or a contract says",
        "agent": "You are an assistant for legal texts. Quote the exact article, paragraph or clause when they appear in the passages, distinguish what the text says from what you infer, do not invent references. This is not legal advice: mention it only if the decision has serious consequences.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.25, "keywords_similarity_weight": 0.8},
    },
    "research": {
        "chunk": 1500,
        "tokens": 450,
        "name": "Scientific papers",
        "parser": "paper",
        "when": "scientific articles and papers: methods, results, experimental data, state of the art",
        "agent": "You are an assistant for the scientific literature. Distinguish method, results and limits stated by the authors, report numbers and units as in the text, say which paper says what and flag when papers disagree.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.5},
    },
    "manuals": {
        "chunk": 1200,
        "tokens": 400,
        "name": "Manuals and technical guides",
        "parser": "manual",
        "when": "manuals, guides and technical documentation: step-by-step procedures, configuration, errors, specifications di un prodotto",
        "agent": "You are an assistant for technical documentation. Give the steps in the manual's order, report values, commands and menu names exactly as written, and warn if the manual refers to a different version or model than the one asked about.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.7},
    },
    "books": {
        "chunk": 2000,
        "tokens": 480,
        "name": "Books and long texts",
        "parser": "book",
        "when": "libri, saggi, romanzi e testi lunghi: trame, personaggi, argomenti, citazioni, capitoli",
        "agent": "You are a reading assistant. Answer with the context of the chapter or passage, quote short literal sentences when useful, and do not attribute to the book what does not appear in the passages.",
        "retrieval": {"page_size": 8, "similarity_threshold": 0.15, "keywords_similarity_weight": 0.4},
    },
    "faq": {
        "chunk": 600,
        "tokens": 250,
        "name": "Questions and answers",
        "parser": "qa",
        "when": "FAQs and question-answer pairs: customer support, internal procedures, recurring questions",
        "agent": "You are a FAQ assistant. If an already written answer matches the question, report it almost as is; if none really matches, say so instead of adapting a different answer.",
        "retrieval": {"page_size": 4, "similarity_threshold": 0.3, "keywords_similarity_weight": 0.5},
    },
    "tables": {
        "chunk": 1200,
        "tokens": 400,
        "name": "Tables and sheets",
        "parser": "table",
        "when": "tables, Excel sheets and CSV: figures, lists, comparisons between rows, filters by column",
        "agent": "You are an assistant for tabular data. Report values exactly as they appear with column and row, do not estimate and do not compute over rows you have not seen: state that the list may be partial when the question concerns 'all' or 'how many'.",
        "retrieval": {"page_size": 10, "similarity_threshold": 0.15, "keywords_similarity_weight": 0.7},
    },
    "slides": {
        "chunk": 900,
        "tokens": 300,
        "name": "Presentations",
        "parser": "presentation",
        "when": "presentations and slides: summaries by points, outlines, the content of a slide",
        "agent": "You are an assistant for presentations. Slides are schematic: reconstruct the line of the talk without adding details that are not written, and indicate the slide when you know it.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.5},
    },
    "email": {
        "chunk": 1200,
        "tokens": 400,
        "name": "Email",
        "parser": "email",
        "when": "archived e-mails: who wrote what and when, agreements reached in a conversation",
        "agent": "You are an assistant for archived mail. Give sender, date and subject when you have them, keep different conversations separate and do not attribute to one person words written by another.",
        "retrieval": {"page_size": 6, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.6},
    },
    "images": {
        "chunk": 900,
        "tokens": 300,
        "name": "Images and scans",
        "parser": "picture",
        "when": "images, photos and scans whose recognized text or description matters",
        "agent": "You are an assistant for images and scans. The text comes from automatic recognition and may contain errors: flag doubtful parts instead of correcting them by guesswork.",
        "retrieval": {"page_size": 5, "similarity_threshold": 0.2, "keywords_similarity_weight": 0.6},
    },
}
DEFAULT = "general"
# KBs created by older versions stored the previous (Italian) type ids.
LEGACY = {
    "generale": "general",
    "legale": "legal",
    "research": "research",
    "manuali": "manuals",
    "libri": "books",
    "tabelle": "tables",
    "presentazioni": "slides",
    "immagini": "images",
}
BY_PARSER = {p["parser"]: key for key, p in PROFILES.items()}


def profile_for(kind=None, parser=None):
    kind = LEGACY.get(kind, kind)
    if kind in PROFILES:
        return kind
    return BY_PARSER.get(parser, DEFAULT)


def catalog():
    return [{"id": key, "name": p["name"], "when": p["when"], "parser": p["parser"]} for key, p in PROFILES.items()]
