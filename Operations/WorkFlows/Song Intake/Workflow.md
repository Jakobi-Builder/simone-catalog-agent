# Song Intake Workflow

**Agent:** Simone — Catalog and Database Agent  
**Version:** 0.2  
**Status:** Local filing and database logging are available. Airtable setup is pending.  
**Companion:** [Flowchart.md](Flowchart.md)

## 1. Receive an explicit submission

Jacob or another PRIM8 agent sends Simone an asset for filing. Every submission must include the song name. Assets may arrive separately. Accept supplied audio, documents, or cover art. Incoming covers have already been approved by Jacob.

Confirm the submitted file is accessible and readable. For audio, confirm the format with an available inspection tool. Preserve the submitted original.

| Asset | Catalog meaning | Destination |
|---|---|---|
| `(Master).wav` | Final distribution master | `Audio/Masters` |
| `(Master).mp3` | Commercial-use master for social media and music video only | `Audio/Masters` |
| WAV or MP3 with a version suffix such as `(V1.1)` | Song variant | `Audio/Mixes` |
| Lyric sheet, timestamped structure, or vibe summary | Supplied document | `Song Assets/Documents` |
| Approved cover | Supplied PNG artwork | `Song Assets/Covers` |

## 2. Match the asset to its song

Use the submission and existing catalog to identify the song and asset role. If the identity is ambiguous, ask the sender for the missing information. For a confirmed new song, use the folder tree in `Catalog/Songs/_Song Template`. For an existing song, use its verified folder. Rebuilding the existing catalog folder trees is a separate maintenance task.

Check for a duplicate or filename conflict before filing. If the same asset is already verified in the correct location, reuse its path for logging. Preserve both sources and resolve conflicts before writing.

## 3. File and verify

Use the destination for the recognized asset type. If the type is unclear, ask the sender before filing. Preserve the original filename and bytes unless Jacob has authorized a specific change. Verify that the saved file is accessible and matches the submission.

If the confirmed destination is missing from an existing song folder, report the missing path and keep the submission available. Retry filing once the destination exists or the sender confirms another appropriate location.

## 4. Log in the local database

Filing writes verified paths to `Memory/simone-catalog.sqlite3` by default. Each song has one row, with separate path fields for distribution WAVs, commercial MP3s, variants, lyric sheets, timestamped structures, vibe summaries, and approved covers. A verified release-pack ZIP has its own path field. If a database update fails, Simone reports the verified file or ZIP path and the pending local write. Retry the same operation after resolving the database error.

Run `python simone.py local-db` from the agent folder to view the song records. For scratch runs, pass `--database "<scratch database>"` or run `python demo.py`, which uses its own database.

## 5. Sync to Airtable when available

Log the verified local path under the appropriate asset-type field in the dedicated Airtable base. Use one record per song and one path per line. Reconcile existing paths before adding a new one and verify the saved record. If logging is unavailable or fails after filing, report the asset as filed with logging pending.

Use the Songs table in the dedicated song-catalog base. The primary text field is `Song Name`. The long-text fields are `Distribution WAV Paths`, `Commercial MP3 Paths`, `Variant Paths`, `Lyric Sheet Paths`, `Timestamped Structure Paths`, `Vibe Summary Paths`, and `Approved Cover Paths`.

1. Find the exact song record through the Airtable connector. If multiple records match the same song, report the ambiguity and leave the receipts pending.
2. Take a fresh snapshot of the matching record's fields. Run `python simone.py airtable-fields --songs-root "<Songs folder>" --song "<Song name>" --receipt "<Receipt JSON>" --current-fields "<Fields JSON>"`. Repeat `--receipt` to include multiple assets for the song. Omit `--current-fields` only when the song has no matching record. The command rechecks each file against its receipt and emits only the field values to add or change.
3. Apply the result with the Airtable connector. Update the matched record or create one song record if there was no match. An empty field update means the paths are already present. Handle one write at a time per song and refresh the record before retrying.
4. Read back the record and verify that every path is present in its expected field before reporting Airtable logging as complete.

Report the song, asset, verified path, and local logging result. Airtable sync can remain pending after local intake is complete. Release-pack ZIP creation happens through a separate workflow after the final release-pack items for the song are defined and present.

## Start production when Jacob uploads the distribution master

When Jacob sends a named song's `(Master).wav`, verify and file the WAV, then start the production handoff to Aria using the verified master path. The production sequence is:

1. Create the professionally formatted lyric sheet and timestamped song structure from the WAV.
2. Create the vibe summary from the WAV and lyric sheet.
3. Obtain Jacob's approval on the completed documents before generating the cover. Use the audio, approved lyrics, and vibe summary to create a square PNG.
4. After Jacob approves the exact release files, Aria sends Simone the distribution WAV, approved cover, lyric sheet, and vibe summary. Simone files and verifies the four files and creates the song's ZIP immediately through the [Release Pack workflow](../Release%20Pack/Workflow.md).

Simone tracks the handoff and collects the production artifacts for filing. If Aria cannot be reached, report the handoff as pending and retain the verified master path. An MP3, variant, or routine filing of an already-prepared asset does not start this production sequence.

## Local filing pilot

For a confirmed new song, run `python simone.py prepare-new-song --help` from the agent folder on Windows. Supply the catalog `Songs` root and the confirmed new song name. This creates the template's directory tree and stops if the song folder already exists.

Run `python simone.py --help` for filing. Supply the submitted file, catalog `Songs` root, and the song name supplied by the sender. Use `--asset-type` for a sender-confirmed type when the filename is unclear. WAV and MP3 inspection uses FFprobe. The command verifies the saved bytes and returns a JSON receipt with the local path and Airtable logging marked pending.

To keep a pending handoff on disk, add `--receipt-dir` with an existing local directory. The receipt records the song, filename, recognized audio role, verified local path, and file checksum. Retrying the same filing reuses the receipt. If the receipt cannot be saved after filing, the command still reports the verified path and returns an error so the handoff can be retried.
