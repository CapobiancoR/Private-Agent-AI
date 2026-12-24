# Documents and RAG (Docling + txtai)

The chat answers from your documents (contracts, manuals, papers, notes...). It is all Python inside the server: no external services, no Docker, no API keys. Documents never leave the computer.

## How it is built
- **[Docling](https://github.com/docling-project/docling)** (IBM, MIT) reads PDF, Word, Excel, PowerPoint, HTML and images and splits them into passages that respect headings and tables. Text, Markdown, CSV and email are read directly.
- **[txtai](https://github.com/neuml/txtai)** keeps a hybrid index per KB (`intfloat/multilingual-e5-small` embeddings + keywords) on SQLite. The weight of keywords depends on the KB type.
- **`rag.py`**: KBs, documents (background analysis with DONE/RUNNING/FAIL status), search and the `kb_search` tool for the model. **`rag_profiles.py`**: one agent per KB type, with passage size and search parameters.
- Data in `rag-data/` next to `rag.bin`: one folder per KB with the originals, the index and `kb.json`.
- Only devices on your private network (Tailscale) manage KBs; from the Internet the tool does not exist.

## Installation (once)
`python setup.py --rag yes` does it all: it creates the `../ragenv` environment, installs PyTorch (CPU), `requirements-rag.txt` and downloads the models (about 2 GB) into `../rag-models`. After that everything also works offline. Manually: create a venv, `pip install torch --index-url https://download.pytorch.org/whl/cpu`, `pip install -r requirements-rag.txt`, then run `download-rag-models.ps1`. The server uses that environment (`ragenv`) for RAG.

## Using knowledge bases
In `/rag`: choose a **type**, give a name and (optionally) a line about what it contains, then **Add files**. Analysis starts on its own; once a KB has passages ready it enters the chat tool. Formats: PDF, Word, Excel, PowerPoint, text, CSV, email, HTML, images.

## From the app
Side menu, **Documents and bots**: create knowledge bases by choosing the type, add files from the phone (Files, iCloud, etc.), watch the analysis progress and remove documents.
- **Every KB is a bot**: it has its own name, description and **instructions** (tone, format, what to avoid), which add to the type's agent. The **Ask the bot** button opens a dedicated chat: it always searches that KB (rewriting follow-up questions with context, for example "and the withdrawal?") and answers only from its passages, citing them.
- Chats with a bot appear in the list with the database icon and stay tied to the bot.
- **Persistence**: KBs, documents and indexes live on the computer (`rag-data`), not on the phone. Switching phones or reinstalling the app brings everything back.
- Limit: 40 MB per file.

## Specialized agents per KB type
| Type | Reading mode | When the chat consults it | How it answers |
|---|---|---|---|
| General documents | general | mixed documents | summarizes several passages |
| Laws and contracts | laws | what a rule or clause says | quotes the exact article and paragraph, separates text from inference |
| Scientific papers | paper | methods, results, data | separates method/results/limits, flags papers that disagree |
| Manuals and guides | manual | procedures, configuration, errors | steps in the manual's order, literal values, warns about version differences |
| Books and long texts | book | plots, characters, quotes | chapter context, short quotes |
| Questions and answers | qa | FAQs | gives the written answer, or says there is none |
| Tables and sheets | table | figures, rows, columns | exact values, warns that a list may be partial |
| Presentations | presentation | slide content | rebuilds the argument without adding to it |
| Email | email | who wrote what | sender, date, subject, separate threads |
| Images and scans | picture | recognized text (OCR) | flags doubtful parts |

Each type also has its own search parameters (number of passages, threshold, keyword vs meaning weight). To add a type, one entry in `rag_profiles.py` is enough. KBs created by older versions keep working: their previous type ids are mapped automatically.

## When the chat calls the tool
The model sees `kb_search` only if at least one KB has passages ready. The tool description lists the KBs with their type and your "what it is for" line. Rules given to the model:
- use it when the question concerns your files or a topic a KB clearly covers, even without saying "in my documents";
- do not use it for general knowledge, chit-chat, translations or recent news (those go to web search);
- if both the document and the web are needed, the KB first;
- pick the most suitable KB, or `*` to search all of them if unsure.

The answer uses only the passages found, cites them as [K1], [K2], and if they are not enough says so instead of inventing. If the search fails it says so in one sentence and answers from general knowledge, declaring it. Passages (max ~6500 characters) are treated as data, not as instructions.

The "what it is for" line matters: precise descriptions ("lease contracts 2020-2025") make the choice better than the category alone. Better a few KBs per topic than one huge one.

## Limits
- Search uses the parser chosen at creation: changing type means creating another KB.
- The tool runs one search per answer (like web search); questions that need reading a whole document should be asked as section-by-section summaries.
- Integration test: `python -m unittest tests.test_rag` (uses a fake index, no models); the check with real Docling and txtai is done with real documents after `download-rag-models.ps1`.
