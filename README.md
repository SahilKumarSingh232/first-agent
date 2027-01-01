# Spend Studio

A mobile-friendly Streamlit expense tracker with Gemini-assisted text and voice commands. Records live in the browser's IndexedDB. Python runs on the Streamlit server and receives data needed to process requests.

## Features

- Dashboard with currency-specific totals, category breakdown, spending trends, recent expenses and budget status
- Manual expense entry, editing, duplication, splitting, merging, bulk category changes and deletion
- Gemini text and audio interpretation with structured responses, clarification and confirmation for expense deletion
- Daily device-local conversation memory, separate from expense history
- Custom columns, dropdowns, arithmetic columns, ordering, visibility, saved views and filters
- Categories, categorization rules, recurring monthly budgets, reports and recent undo
- JSON backup and restore with merge or replacement, CSV export and optional browser file saving
- Browser transaction acknowledgments, revision checks and retry on failed writes

## Windows setup

Install Python 3.12, then open PowerShell in this folder.

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py
~~~

Open the local URL printed by Streamlit. If activation is unavailable, run commands with .\.venv\Scripts\python.exe instead, for example:

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

The storage component is plain HTML and JavaScript in components/device_storage. Streamlit serves it directly. No Node build is required.

## Gemini settings

Open Settings → AI, enter a Gemini API key, and select **Use key for this session**. Select a model and use **Test connection**. Testing makes a small API request and may incur charges. Remove the session key with **Remove session key**. Manual features work without a key.

An optional server default can be set in .env:

~~~dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
DEFAULT_CURRENCY=INR
~~~

A user-provided key takes precedence for that Streamlit session. Removing it restores the server default if configured. Keys are excluded from browser state and backups. Free-tier access, quotas and pricing depend on the model and account. The default model supports audio input and structured outputs according to the [Gemini model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite). See also [audio input](https://ai.google.dev/gemini-api/docs/audio) and [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output).

On the dashboard, tap the microphone, speak, and pause for one second to submit automatically. Tap again for a follow-up. The expense table appears below the conversation. Use **AI Assistant** to type commands or enable **Read responses aloud**. Additions and edits save directly. Expense deletions require confirmation. Edit cells on the dashboard and select **Save table changes**. Examples include “Add 250 rupees for lunch today”, “Show food expenses last month”, and “Set my monthly food budget to 5000”. Ambiguous or incomplete commands may need clarification. API requests send the command or audio, bounded conversation context, and relevant record metadata to Gemini. Review the applicable [Gemini API terms](https://ai.google.dev/gemini-api/terms) before sending personal data.

## Android access

Host the Streamlit server at an HTTPS address reachable by the phone. Open that address in Chrome or another modern Android browser. Allow microphone access when prompted. Remote microphone access requires a secure context such as HTTPS. A plain LAN HTTP address may display the app but usually cannot record audio.

For a LAN layout check, start Streamlit with:

~~~powershell
streamlit run app.py --server.address 0.0.0.0
~~~

Open the computer's LAN address and Streamlit port on the phone if the network permits it. For voice, deploy behind HTTPS or use an HTTPS-capable hosting service. Configure the server's public URL and WebSocket forwarding according to the host's Streamlit deployment instructions. The phone needs a connection to the running server. Full offline operation and PWA installation are not provided by this Streamlit app.

## Storage and backups

Settings → Storage shows the browser save time and storage mode. Browser storage is the default. IndexedDB belongs to the browser and site origin, so different devices, browser profiles or deployment addresses have separate records. Clearing site data can remove records. Keep a JSON backup somewhere you control.

Choose **Export JSON backup** for the full versioned state or **Export expenses CSV** for rows. Choose a JSON file under **Import JSON backup**, select merge or replace, and review the preview before confirming. Merge keeps existing records with matching IDs. Replacement can remove existing data. Recent changes can be undone from Storage. **Review deletion of local data** clears the current app data and undo history after confirmation. Previously downloaded files remain untouched.

Select **Local file with browser recovery** to track file backup status. When the browser exposes the File System Access save picker, the storage component offers **Save JSON to file**. The picker asks for a destination and permission. If unavailable or denied, use the downloadable JSON backup. A download does not update the original file. Browser recovery storage remains active in file mode. Android browsers may lack direct file-writing APIs.

If storage fails, retry or download the unsaved snapshot. If another tab changed the data, reload the device version before retrying your change. Temporary sessions are available when browser storage cannot open and require a backup to retain work.

## Existing project data

The previous SQLite-based application and mobile files remain in the project. The new app does not automatically read or alter expenses.db. To transfer an explicitly selected legacy database, create a new backup file:

~~~powershell
python legacy_to_backup.py expenses.db migrated-backup.json
~~~

Import that file through Settings → Storage. The converter reads the database without modifying it. Legacy Housing maps to Rent, and the most recent legacy budget per category and currency becomes a recurring monthly limit. The previous interface remains available as legacy_app.py with its separate dependencies in requirements.legacy.txt. See README.legacy.md for its original instructions.

## Data and architecture

The displayed expense ID runs from 1 to the number of expenses and is renumbered
after deletion. Internal identifiers remain stable for saved references and undo.
Payment Method is removed from the interface and CSV exports. Historical values
remain in JSON backups for compatibility.

- app.py coordinates Streamlit, device events and confirmation.
- tracker/models.py defines Pydantic state and integer minor-unit money. All supported currencies use two decimal places. Amount 250 INR is stored as 25000 paise.
- tracker/services.py contains deterministic operations, filtering, budget calculations and undo.
- tracker/gemini.py translates structured Gemini responses into registered operations.
- tracker/backup.py validates versioned JSON backups. Schema version 1 is supported.
- tracker/ui.py and tracker/settings_ui.py render the pages.
- tracker/browser_store.py bridges the static JavaScript component to Streamlit.

The browser commits snapshots in IndexedDB transactions and acknowledges successful writes. A revision check detects competing tab writes. The server holds session state for processing. No shared server expense database is used by app.py. Conversation history resets on the device's local date change, on reopening and before a new AI command. Other data remains intact. The browser checks the date periodically while open.

Money is calculated with integers and Decimal. Totals stay separate by currency. Budgets recur each month until edited or deleted. Splitting records the user's share, rounded up to the nearest minor unit, and notes the original bill. Merging requires a single currency.

## Tests

~~~powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
~~~

Development dependencies also cover the preserved legacy tests. Gemini tests use mocked clients and do not make paid API calls.

For a real browser smoke test, start the app on port 8765 in another terminal.

~~~powershell
streamlit run app.py --server.port 8765
python tests/browser_smoke.py --edge
~~~

The test uses installed Microsoft Edge on Windows. Alternatively install Playwright Chromium with `python -m playwright install chromium` and omit `--edge`. The test checks mobile viewport navigation, IndexedDB save and reload, simulated save failure and retry, backup controls, and separate browser contexts.

Run `python tests/voice_smoke.py --edge` to check microphone start, one-second silence detection, and WAV submission using synthetic audio.

### Android manual checklist

1. Open the HTTPS deployment in Chrome and verify navigation and readable forms.
2. Add an expense, save it, reload, and check the dashboard.
3. Grant microphone permission, record a command and check the result. Confirm a deletion when prompted. Deny permission once and verify text fallback.
4. Set a budget and customize a column, then reopen the app.
5. Export and restore a JSON backup. Check the restored records and confirm if replacement removes expenses.
6. Reopen on the next local day and verify only the conversation resets.
7. Check browser storage availability and file-save fallback.

## Graphify

Graphify maps project structure for coding agents. It does not manage application conversation memory or browser storage. The [Graphify repository](https://github.com/Graphify-Labs/graphify) identifies the official PyPI package as graphifyy.

~~~powershell
python -m pip install graphifyy
graphify install --platform codex --project
graphify update tracker --no-cluster
graphify explain mutate --graph tracker/graphify-out/graph.json
~~~

The update command builds a local code graph without an LLM. Query the graph when tracing changes, then refresh it after edits. Generated graph output is ignored by Git. The project graph was generated for the tracker package.

## Troubleshooting

- **Microphone unavailable:** use HTTPS or localhost and check browser microphone permissions.
- **Gemini fails:** check the key, model ID, network and account quota. Retry with text if audio processing fails.
- **Storage unavailable:** check site storage settings and available space. Export a backup before clearing browser data.
- **Different records on another device:** export and import a backup. Devices do not automatically sync.
- **File picker missing:** use JSON download and import. Direct file writing depends on browser support and permission.
- **Stale tab:** reload the stored version when prompted, then retry the change.

## Verification

Python unit tests and the Edge mobile-viewport browser smoke test were run locally. Live Gemini requests and a physical Android device were not tested because no test key or Android device was supplied.
