# Spend Studio

A local voice expense tracker using Streamlit, SQLite, Plotly and NVIDIA's hosted Nemotron API.

## Windows setup

Open PowerShell in this folder with Python 3.12 installed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `NVIDIA_API_KEY` to your NVIDIA Build key. The default `NVIDIA_MODEL` is `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, a multimodal model for audio and text. `DEFAULT_CURRENCY` defaults to INR. An optional `EXPENSE_DB_PATH` can point to an existing directory's database file.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed by Streamlit. Stop with Ctrl+C.

## Mobile progressive web app

The mobile app stores expenses in the phone browser's IndexedDB. Each device has its own records. The Streamlit app continues to use the PC's SQLite database independently.

Run the mobile app locally from PowerShell

```powershell
.\.venv\Scripts\python.exe -m uvicorn mobile_server:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000 on your computer. For a phone, host the FastAPI app on an HTTPS-capable Python host. Streamlit Community Cloud runs the Streamlit entry point and does not host this separate PWA. Configure NVIDIA_API_KEY, NVIDIA_MODEL and DEFAULT_CURRENCY on the Python host. The NVIDIA key stays on the server. The mobile app does not require a paid database. Hosting and NVIDIA usage are subject to each provider's limits. Use a private deployment for personal use.

On iPhone, open the HTTPS URL in Safari and choose **Share → Add to Home Screen**. On Android, open it in Chrome and choose **Install app** or **Add to Home screen**. Allow microphone access. Microphones require HTTPS or localhost.

### Using and backing up phone records

On **Record**, tap the microphone and speak. Recording stops after one second of detected silence. Audio is sent to NVIDIA for transcription and interpretation. New expenses are saved on the phone automatically. Questions are answered using the phone's records. Deletions and voice-requested updates require confirmation. You can also expand **Type a command instead**.

Use **Expenses** to review, search, edit and delete records. Choose **Export backup** to download a JSON file. **Restore backup** validates the file and asks before replacing the phone's current records. Keep a backup somewhere you can access if browser data is cleared. Browser storage can be removed by the device or user. The app does not automatically sync across devices. Viewing saved records can work offline after the app has loaded; AI commands need internet access.

### Transfer existing PC expenses

From the project folder, run

```powershell
.\.venv\Scripts\python.exe export_phone_backup.py
```

This creates `spend-studio-backup.json` from the configured SQLite database. Transfer the file to your phone and use **Expenses → Restore backup**. If the output file already exists, use `--output another-backup.json`. Restoring replaces existing phone records. Export them first if you need to keep them.

For mobile JavaScript unit tests, with Node.js installed, run `node --test tests/mobile.test.cjs`.

## Editing expenses by command

On **Record**, speak or type a request such as “Change yesterday's lunch to Food,”
“Set the amount of my latest coffee expense to 120 rupees,” or
“Change all taxi expenses to Transport.”

The app matches descriptions, dates, categories and other details against existing
rows. Review the before-and-after table and select **Confirm changes** to save.
If a singular reference matches several rows, describe it more precisely or
explicitly request all matches. For updates without IDs, expense details are sent
to NVIDIA to identify the matching rows. Changes are cancelled if a previewed row
has changed in the meantime.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use mocked API responses and temporary databases.

## References

- [NVIDIA API quickstart](https://docs.api.nvidia.com/nim/docs/api-quickstart)
- [Nemotron Omni model reference](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3-nano-omni-30b-a3b-reasoning)

