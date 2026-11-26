# NordWarden CSVMerger

Merge your **NordPass** and **Bitwarden** password exports into one CSV file you can import into **Notion**, and turn it back into files both managers can import.

- Detects each export's format automatically.
- Merges duplicate logins and flags ones with **different passwords**.
- Keeps cards, identities, notes, TOTP, folders, favorites and custom fields.
- Runs entirely on your computer. Nothing is uploaded.

> ⚠️ Notion is not a password manager. Anyone with access to your workspace can see what you import. Use a private workspace, and **delete every CSV file when you're done**, since they contain your passwords in plain text.

---

## 1. Export your passwords

- **NordPass:** Settings → Export Items → CSV
- **Bitwarden:** Web vault → Tools → Export vault → `.csv`

Bitwarden's CSV export only includes logins and notes, not cards or identities.

## 2. Merge

1. Open **[neoms-corp.github.io/nordwarden-merge](https://neoms-corp.github.io/nordwarden-merge/)**.
2. Drag your CSV exports onto the page.
3. Click **Merge**, check the preview, then click **Download notion_import.csv**.

Your files never leave your computer. To use it offline, download `index.html` from this repo and open it in your browser.

## 3. Import into Notion

1. In Notion, click **Import → CSV** and choose `notion_import.csv`.
2. Change these column types:
   - **Type**, **Source**, **Folder** → Select
   - **Favorite**, **Reprompt**, **Archived**, **Conflict** → Checkbox
   - **URL** → URL
   - **Card Number**, **CVC**, **PIN**, **Phone**, **ZIP**, **Expiry Date** → Text (otherwise Notion drops leading zeros)
3. Filter on **Conflict = checked** to review logins where the two managers had different passwords.

## 4. Clean up

Delete your exports and `notion_import.csv`, then empty the Recycle Bin or Trash.

---

## Going back to NordPass and Bitwarden

1. If you edited the list in Notion, export it: **⋯ → Export → Markdown & CSV**, then unzip it.
2. Open the [web version](https://neoms-corp.github.io/nordwarden-merge/), go to **Back to NordPass / Bitwarden**, and drop in your CSV.
3. Download both files and import them:
   - **NordPass:** Settings → Import Items → CSV
   - **Bitwarden:** Tools → Import data → **Bitwarden (json)**
4. Delete both files afterward.

Before importing:
- Rows still marked **Conflict** come out as two entries. Delete the wrong one first.
- Importing adds to what's already in your vault, so you may get duplicates. Import into an empty vault for a clean result.
- Fields a manager has no place for are added to the end of that item's note.

## How duplicates are matched

Two logins are the same if they have the same website and username (`www.` and capital letters are ignored).

- **Same password:** merged into one row, with Source set to `Both`.
- **Different password:** both kept and marked `Conflict`.

Cards, identities and notes are never merged.

## Command line (optional)

If you'd rather use Python 3, put the scripts in the same folder as your exports and run:

```
py merge_vaults.py nordpass.csv bitwarden.csv -o notion_import.csv
py export_vaults.py notion_import.csv
```

On Mac, use `python3` instead of `py`. Add `--excel` to the merge to also get a copy that opens correctly in Excel (for viewing only), or `--skip-archived` to the export to leave out archived items.

To try it with fake data, use the files in `samples/`.

## License

MIT
