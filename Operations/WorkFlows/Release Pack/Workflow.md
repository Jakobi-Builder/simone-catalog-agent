# Release Pack Workflow

Aria sends Simone the song name and the four exact files Jacob approved:

- Distribution master WAV
- Approved cover art PNG
- Lyric sheet
- Vibe summary

Verify that Aria's handoff carries Jacob's approval. File and verify all four assets, then create the ZIP immediately in the song's `Release Pack` folder. No separate packaging request is needed. The ZIP contains exactly those four files at their paths relative to the song folder. Preserve a conflicting existing ZIP and report it. Retry a partial handoff using the same files to reuse verified copies and receipts.

## Local packaging pilot

After Jacob approves the four exact assets, Aria can prepare the handoff with `python simone.py prepare-aria-handoff --help`. The command outputs JSON. Save it as a new file and send it directly to Simone. The referenced files must be accessible to Simone. A handoff can use absolute asset paths or paths relative to the handoff file.

```json
{
  "sender": "Aria",
  "song": "Song Name",
  "jacob_approved": true,
  "files": {
    "distribution_wav": "Song Name (Master).wav",
    "approved_cover": "Cover.png",
    "lyric_sheet": "Lyrics.txt",
    "vibe_summary": "Vibe Summary.txt"
  }
}
```

Run `python simone.py release-pack --handoff "Aria release handoff.json" --songs-root "<Songs folder>" --receipt-dir "<Receipts folder>"`. Confirm Aria's identity and the approval from the message that delivers the handoff. The JSON records those claims for the command. Simone logs the four filed paths and verified ZIP path in SQLite and retains receipts for Airtable sync. Run `python demo.py` on Windows with FFprobe to try the handoff against a scratch catalog and database.
