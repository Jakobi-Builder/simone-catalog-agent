"""Run Simone's local workflow on disposable sample assets."""

from base64 import b64decode
import json
from pathlib import Path
from contextlib import closing
import sqlite3
import subprocess
import sys
import tempfile
import wave
from zipfile import ZipFile


def run_simone(arguments, songs_root):
    script = Path(__file__).with_name("simone.py")
    result = subprocess.run(
        [sys.executable, str(script), *map(str, arguments), "--songs-root", str(songs_root)],
        capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def main():
    scratch = Path(tempfile.mkdtemp(prefix="simone-demo-"))
    songs_root = scratch / "Songs"
    database = scratch / "simone-catalog.sqlite3"
    template = songs_root / "_Song Template"
    for folder in ("Audio/Masters", "Song Assets/Documents", "Song Assets/Covers", "Release Pack"):
        (template / folder).mkdir(parents=True)
    receipts = scratch / "Intake Receipts"
    receipts.mkdir()
    source = scratch / "Submitted lyrics.txt"
    source.write_text("Sample document supplied to Simone.\n", encoding="utf-8")

    song = run_simone(["prepare-new-song", "--song", "Demo Song"], songs_root)
    filing_arguments = [source, "--song", "Demo Song", "--asset-type", "lyric_sheet",
                        "--receipt-dir", receipts, "--database", database]
    filed = run_simone(filing_arguments, songs_root)
    retried = run_simone(filing_arguments, songs_root)
    receipt = json.loads(Path(filed["receipt_path"]).read_bytes())
    if (filed["filing"] != "filed" or retried["filing"] != "reused"
            or retried["receipt_path"] != filed["receipt_path"]
            or receipt["airtable"] != "pending"
            or Path(receipt["local_path"]).read_bytes() != source.read_bytes()):
        raise RuntimeError("The filing or pending receipt did not verify.")

    (Path(song["song_folder"]) / "Song Assets" / "Unlisted.txt").write_text(
        "This file is outside the demo release pack.", encoding="utf-8",
    )
    master = scratch / "Demo Song (Master).wav"
    with wave.open(str(master), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(1600))
    cover = scratch / "Approved cover.png"
    cover.write_bytes(b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jI1sAAAAASUVORK5CYII="
    ))
    vibe = scratch / "Vibe summary.txt"
    vibe.write_text("Sample vibe summary supplied by Aria.", encoding="utf-8")
    manifest = scratch / "Aria release handoff.json"
    prepared = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("simone.py")), "prepare-aria-handoff",
         "--song", "Demo Song", "--distribution-wav", str(master), "--approved-cover", str(cover),
         "--lyric-sheet", str(source), "--vibe-summary", str(vibe), "--jacob-approved"],
        check=True, capture_output=True,
    )
    manifest.write_bytes(prepared.stdout)
    handoff = ["release-pack", "--handoff", manifest, "--receipt-dir", receipts,
               "--database", database]
    pack = run_simone(handoff, songs_root)
    repeated_pack = run_simone(handoff, songs_root)
    if pack["packaging"] != "created" or repeated_pack["packaging"] != "reused":
        raise RuntimeError("The verified pack was not reused on retry.")
    expected = {
        "Audio/Masters/Demo Song (Master).wav": master,
        "Song Assets/Covers/Approved cover.png": cover,
        "Song Assets/Documents/Submitted lyrics.txt": source,
        "Song Assets/Documents/Vibe summary.txt": vibe,
    }
    with ZipFile(pack["zip_path"]) as archive:
        if (sorted(archive.namelist()) != sorted(expected)
                or any(archive.read(name) != asset.read_bytes() for name, asset in expected.items())):
            raise RuntimeError("The demo release pack did not verify.")

    field_arguments = ["airtable-fields", "--song", "Demo Song"]
    for asset in pack["filed_assets"]:
        field_arguments.extend(["--receipt", asset["receipt_path"]])
    fields = run_simone(field_arguments, songs_root)["fields"]
    expected_fields = {
        "Song Name": "Demo Song",
        "Distribution WAV Paths": str(Path(song["song_folder"]) / "Audio/Masters" / master.name),
        "Approved Cover Paths": str(Path(song["song_folder"]) / "Song Assets/Covers" / cover.name),
        "Lyric Sheet Paths": filed["local_path"],
        "Vibe Summary Paths": str(Path(song["song_folder"]) / "Song Assets/Documents" / vibe.name),
    }
    if fields != expected_fields:
        raise RuntimeError("The Airtable fields did not match the filed release assets.")
    current_fields = scratch / "Airtable demo fields.json"
    current_fields.write_text(json.dumps(fields, indent=2), encoding="utf-8")
    field_retry = run_simone([*field_arguments, "--current-fields", current_fields], songs_root)
    if field_retry["fields"]:
        raise RuntimeError("The Airtable retry would write duplicate paths.")
    with closing(sqlite3.connect(database)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute("SELECT * FROM songs")]
    expected_local = {**expected_fields, "Release Pack Path": pack["zip_path"]}
    if len(rows) != 1 or any(rows[0][key] != value for key, value in expected_local.items()):
        raise RuntimeError("The local database does not contain the expected song record.")

    print("Verified filing, the release ZIP, the local database, and the Airtable field payload.")
    print(f"Scratch catalog: {song['song_folder']}")
    print(f"Aria handoff: {manifest}")
    print(f"Pending Airtable receipt: {filed['receipt_path']}")
    print(f"Verified release ZIP: {pack['zip_path']}")
    print(f"Local SQLite database: {database}")
    print(f"Airtable payload preview: {current_fields}")


if __name__ == "__main__":
    main()
