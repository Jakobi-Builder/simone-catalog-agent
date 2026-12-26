"""Simone's explicitly requested local catalog operations."""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


ASSET_FOLDERS = {
    "distribution_master": "Audio/Masters",
    "commercial_master": "Audio/Masters",
    "variant": "Audio/Mixes",
    "lyric_sheet": "Song Assets/Documents",
    "timestamped_structure": "Song Assets/Documents",
    "vibe_summary": "Song Assets/Documents",
    "approved_cover": "Song Assets/Covers",
}
AUDIO_TYPES = {"distribution_master", "commercial_master", "variant"}
AIRTABLE_FIELDS = {
    "distribution_master": "Distribution WAV Paths",
    "commercial_master": "Commercial MP3 Paths",
    "variant": "Variant Paths",
    "lyric_sheet": "Lyric Sheet Paths",
    "timestamped_structure": "Timestamped Structure Paths",
    "vibe_summary": "Vibe Summary Paths",
    "approved_cover": "Approved Cover Paths",
}
LOCAL_DATABASE = Path(__file__).resolve().parent / "Memory" / "simone-catalog.sqlite3"
LOCAL_FIELDS = ("Song Name", *AIRTABLE_FIELDS.values(), "Release Pack Path")


def file_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def classify(name):
    name = name.casefold()
    if name.endswith("(master).wav"):
        return "distribution_master"
    if name.endswith("(master).mp3"):
        return "commercial_master"
    if Path(name).suffix in {".wav", ".mp3"} and re.search(r"\(v\d+\.\d+\)$", Path(name).stem):
        return "variant"
    return None


def resolve_asset_type(source, declared):
    inferred = classify(source.name)
    if declared is None:
        if inferred is None:
            raise ValueError("Ask the sender to identify the asset type before filing.")
        return inferred
    if (declared in AUDIO_TYPES or inferred is not None) and declared != inferred:
        raise ValueError("The declared asset type conflicts with the audio filename.")
    suffix = source.suffix.casefold()
    if declared == "approved_cover" and suffix != ".png":
        raise ValueError("The approved cover must be a PNG.")
    if declared not in AUDIO_TYPES and suffix in {".wav", ".mp3"}:
        raise ValueError("An audio file cannot be filed as a document or cover.")
    return declared


def validate_audio(source, suffix):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=index:format=format_name,duration",
         "-of", "json", str(source)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if result.returncode:
        raise ValueError("FFprobe could not read the submitted audio.")
    probe = json.loads(result.stdout)
    audio_format = probe.get("format", {})
    if (not probe.get("streams")
            or suffix[1:] not in audio_format.get("format_name", "").split(",")
            or float(audio_format.get("duration", 0)) <= 0):
        raise ValueError(f"The file does not contain readable {suffix[1:]} audio.")


def song_location(songs_root, song):
    songs_root = songs_root.resolve(strict=True)
    song_folder = songs_root / song
    if (not song or Path(song).name != song or song_folder.parent != songs_root
            or song.casefold() == "_song template"
            or song.endswith((" ", "."))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', song)
            or getattr(os.path, "isreserved", lambda name: False)(song)):
        raise ValueError("Use a valid song folder name other than _Song Template.")
    return song_folder


def existing_song_folder(songs_root, song):
    song_folder = song_location(songs_root, song)
    resolved = song_folder.resolve(strict=True)
    if resolved != song_folder or not song_folder.is_dir():
        raise ValueError("Select an existing song folder directly under Songs.")
    return resolved


def template_directories(template):
    def raise_walk_error(error):
        raise error

    directories = []
    for parent, names, _ in os.walk(template, onerror=raise_walk_error):
        for name in sorted(names):
            folder = Path(parent) / name
            if folder.resolve(strict=True) != folder:
                raise ValueError(f"Template contains a redirected directory: {folder}")
            directories.append(folder.relative_to(template))
    if not directories:
        raise ValueError("The song template contains no folders.")
    return directories


def prepare_new_song(songs_root, song):
    destination = song_location(songs_root, song)
    if os.path.lexists(destination):
        raise ValueError(f"A song folder already exists: {destination}")
    template = destination.parent / "_Song Template"
    if template.resolve(strict=True) != template or not template.is_dir():
        raise ValueError("Songs must contain an accessible _Song Template folder.")
    directories = template_directories(template)

    # Windows rename publishes the complete tree and refuses existing targets.
    if os.name != "nt":
        raise ValueError("Song folder creation requires the Windows catalog host.")
    with tempfile.TemporaryDirectory(prefix=".simone-", dir=destination.parent) as stage:
        candidate = Path(stage) / "song"
        candidate.mkdir()
        for relative in directories:
            (candidate / relative).mkdir()
        candidate.rename(destination)

    if set(template_directories(destination)) != set(directories):
        raise ValueError("The new song folder does not match the template tree.")
    return {
        "song": song,
        "song_folder": str(destination),
        "directories": sorted(item.as_posix() for item in directories),
    }


def file_asset(source, songs_root, song, asset_type=None):
    asset_type = resolve_asset_type(source, asset_type)
    folder = ASSET_FOLDERS[asset_type]
    submitted_name = source.name
    source = source.resolve(strict=True)
    song_folder = existing_song_folder(songs_root, song)

    destination_folder = (song_folder / folder).resolve(strict=True)
    if not destination_folder.is_relative_to(song_folder) or not destination_folder.is_dir():
        raise ValueError("Select an existing destination inside the song folder.")
    if not source.is_file() or not source.stat().st_size:
        raise ValueError("The submitted asset must be a readable, nonempty file.")

    destination = destination_folder / submitted_name
    digest = file_digest(source)
    suffix = Path(submitted_name).suffix.lower()
    if suffix in {".wav", ".mp3"}:
        validate_audio(source, suffix)

    if not os.path.lexists(destination):
        with tempfile.TemporaryDirectory(prefix=".simone-", dir=destination_folder) as stage:
            candidate = Path(stage) / "asset"
            shutil.copyfile(source, candidate)
            if file_digest(candidate) != digest or file_digest(source) != digest:
                raise ValueError("The source changed while the asset was being filed.")
            try:
                # Publish a verified copy without replacing a concurrent arrival.
                os.link(candidate, destination)
                result = "filed"
            except FileExistsError:
                result = "reused"
    else:
        result = "reused"

    if (destination.resolve(strict=True) != destination or not destination.is_file()
            or file_digest(destination) != digest):
        raise ValueError("The destination has conflicting content. Existing files were preserved.")

    return {
        "song": song_folder.name,
        "filename": submitted_name,
        "audio_role": classify(submitted_name),
        "asset_type": asset_type,
        "local_path": str(destination),
        "sha256": digest,
        "filing": result,
        "airtable": "pending",
    }


def save_pending_receipt(directory, receipt):
    record = {key: value for key, value in receipt.items() if key != "filing"}
    payload = (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    receipt_id = hashlib.sha256(payload).hexdigest()
    destination = directory / f"{receipt_id}.json"
    with tempfile.TemporaryDirectory(prefix=".simone-", dir=directory) as stage:
        candidate = Path(stage) / "receipt.json"
        candidate.write_bytes(payload)
        try:
            os.link(candidate, destination)
        except FileExistsError:
            pass  # A repeat filing should reference the same pending receipt.
    if destination.resolve(strict=True) != destination or destination.read_bytes() != payload:
        raise ValueError("The existing receipt does not match the verified filing.")
    return destination


def verified_asset(receipt, song_folder):
    if not isinstance(receipt, dict) or receipt.get("airtable") != "pending":
        raise ValueError("Expected a pending filing receipt.")
    if receipt.get("song") != song_folder.name:
        raise ValueError("Receipt belongs to a different song.")
    asset_type = receipt.get("asset_type")
    if not isinstance(asset_type, str) or asset_type not in AIRTABLE_FIELDS:
        raise ValueError("Receipt has no recognized asset type.")
    local_path = receipt.get("local_path")
    if not isinstance(local_path, str) or not Path(local_path).is_absolute():
        raise ValueError("Receipt has no absolute catalog path.")
    source = Path(local_path)
    folder = (song_folder / ASSET_FOLDERS[asset_type]).resolve(strict=True)
    if (not folder.is_relative_to(song_folder) or source.resolve(strict=True) != source
            or source.parent != folder or source.name != receipt.get("filename")
            or not source.is_file() or file_digest(source) != receipt.get("sha256")):
        raise ValueError(f"Filed asset differs from the verified receipt: {source}")
    resolve_asset_type(source, asset_type)
    return AIRTABLE_FIELDS[asset_type], source


def airtable_fields(song_folder, receipts, current):
    if current is not None and (
            not isinstance(current, dict) or current.get("Song Name") != song_folder.name):
        raise ValueError("The existing Airtable record must match the supplied song name.")
    fields = {"Song Name": song_folder.name} if current is None else {}
    current = current or {}
    for receipt in receipts:
        field, path = verified_asset(receipt, song_folder)
        value = fields.get(field, current.get(field, ""))
        if not isinstance(value, str):
            raise ValueError(f"Expected a text field in Airtable: {field}")
        if not any(line.strip() and Path(line) == path for line in value.splitlines()):
            fields[field] = value.rstrip("\r\n") + "\n" + str(path) if value else str(path)
    return fields


def init_local_database(database):
    columns = ", ".join(f'"{name}" TEXT NOT NULL DEFAULT \'\'' for name in LOCAL_FIELDS[1:])
    with closing(sqlite3.connect(database, timeout=10)) as db, db:
        db.execute(f'CREATE TABLE IF NOT EXISTS songs ("Song Name" TEXT PRIMARY KEY '
                   f'COLLATE NOCASE NOT NULL, {columns})')


def log_local_assets(database, song_folder, receipts, zip_path=None):
    init_local_database(database)
    with closing(sqlite3.connect(database, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute('SELECT * FROM songs WHERE "Song Name" = ?', (song_folder.name,)).fetchone()
        changes = airtable_fields(song_folder, receipts, dict(row) if row is not None else None)
        if zip_path is not None:
            changes["Release Pack Path"] = zip_path
        if row is None:
            db.execute('INSERT INTO songs ("Song Name") VALUES (?)', (changes.pop("Song Name"),))
        if changes:
            assignments = ", ".join(f'"{name}" = ?' for name in changes)
            db.execute(f'UPDATE songs SET {assignments} WHERE "Song Name" = ?',
                       (*changes.values(), song_folder.name))
        saved = db.execute('SELECT * FROM songs WHERE "Song Name" = ?', (song_folder.name,)).fetchone()
        if saved is None or any(saved[key] != value for key, value in changes.items()):
            raise ValueError("The local database update did not verify.")


def verify_release_pack(path, expected):
    with ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("The ZIP item list differs from the supplied final items.")
        for name, digest in expected.items():
            with archive.open(name) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != digest:
                    raise ValueError(f"The ZIP bytes differ from the final item: {name}")


def release_pack(songs_root, song, final_items, verified_digests):
    song_folder = existing_song_folder(songs_root, song)
    pack_folder = song_folder / "Release Pack"
    if pack_folder.resolve(strict=True) != pack_folder or not pack_folder.is_dir():
        raise ValueError("The song must have an existing Release Pack folder.")
    destination = pack_folder / f"{song}.zip"
    if not final_items:
        raise ValueError("Supply the complete list of final release-pack items.")

    sources = {}
    for relative in final_items:
        if relative.anchor or ".." in relative.parts:
            raise ValueError(f"Use a song-relative path for each final item: {relative}")
        source = (song_folder / relative).resolve(strict=True)
        if (not source.is_relative_to(song_folder) or not source.is_file()
                or source == destination or not source.stat().st_size):
            raise ValueError(f"Invalid final release-pack item: {relative}")
        name = source.relative_to(song_folder).as_posix()
        if name in sources:
            raise ValueError(f"Final release-pack item listed twice: {name}")
        sources[name] = source
    expected = {name: file_digest(source) for name, source in sources.items()}
    if expected != verified_digests:
        raise ValueError("A catalog asset changed after filing. Reverify Aria's handoff.")

    result = "reused"
    if not os.path.lexists(destination):
        with tempfile.TemporaryDirectory(prefix=".simone-", dir=pack_folder) as stage:
            candidate = Path(stage) / "release.zip"
            with ZipFile(candidate, "w", compression=ZIP_DEFLATED) as archive:
                for name, source in sources.items():
                    archive.write(source, name)
            verify_release_pack(candidate, expected)
            if any(file_digest(source) != expected[name] for name, source in sources.items()):
                raise ValueError("A final item changed while the ZIP was being created.")
            try:
                os.link(candidate, destination)
                result = "created"
            except FileExistsError:
                pass  # A concurrent request published a pack. Verify it below.

    if destination.resolve(strict=True) != destination:
        raise ValueError("The release-pack ZIP must be a regular catalog file.")
    verify_release_pack(destination, expected)
    return {"song": song, "zip_path": str(destination), "packaging": result,
            "items": list(expected)}


def filing_cli(argv):
    parser = argparse.ArgumentParser(
        description="File an explicitly submitted asset and return its verified local path.",
        epilog="Other operations: prepare-new-song, release-pack, and airtable-fields.",
    )
    parser.add_argument("source", type=Path, help="The explicitly submitted file")
    parser.add_argument("--songs-root", type=Path, required=True)
    parser.add_argument("--song", required=True, help="The confirmed, existing song folder")
    parser.add_argument("--asset-type", choices=ASSET_FOLDERS,
                        help="The sender-confirmed type when the filename is unclear")
    parser.add_argument("--receipt-dir", type=Path,
                        help="An existing local directory for pending Airtable receipts")
    parser.add_argument("--database", type=Path, default=LOCAL_DATABASE,
                        help="Local SQLite database to update after filing")
    args = parser.parse_args(argv)
    try:
        receipt_dir = args.receipt_dir.resolve(strict=True) if args.receipt_dir else None
        if receipt_dir is not None and not receipt_dir.is_dir():
            raise ValueError("Receipt location must be an existing directory.")
        receipt = file_asset(args.source, args.songs_root, args.song, args.asset_type)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Filing failed: {error}\n")
    if receipt_dir is not None:
        try:
            receipt["receipt_path"] = str(save_pending_receipt(receipt_dir, receipt))
        except (OSError, RuntimeError, ValueError) as error:
            print(json.dumps(receipt, indent=2))
            parser.exit(1, f"Asset verified in catalog. Pending receipt could not be saved: {error}\n")
    try:
        song_folder = existing_song_folder(args.songs_root, args.song)
        log_local_assets(args.database, song_folder, [receipt])
        receipt["local_database"] = "logged"
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        receipt["local_database"] = "pending"
        print(json.dumps(receipt, indent=2))
        parser.exit(1, f"Asset verified in catalog. Local database logging failed: {error}\n")
    print(json.dumps(receipt, indent=2))


def read_aria_handoff(path):
    path = path.resolve(strict=True)
    handoff = json.loads(path.read_text(encoding="utf-8-sig"))
    roles = {"distribution_wav", "approved_cover", "lyric_sheet", "vibe_summary"}
    if (not isinstance(handoff, dict) or handoff.get("sender") != "Aria"
            or handoff.get("jacob_approved") is not True):
        raise ValueError("The handoff must be from Aria and carry Jacob's approval.")
    song = handoff.get("song")
    files = handoff.get("files")
    if not isinstance(song, str) or not song.strip():
        raise ValueError("Aria must supply the song name.")
    if (not isinstance(files, dict) or set(files) != roles
            or any(not isinstance(value, str) or not value.strip() for value in files.values())):
        raise ValueError("Aria must supply paths for exactly the four required release-pack items.")
    return song, {role: path.parent / value for role, value in files.items()}


def prepare_aria_handoff_cli(argv):
    parser = argparse.ArgumentParser(
        prog="simone.py prepare-aria-handoff",
        description="Prepare the approved release handoff Aria sends to Simone.",
    )
    parser.add_argument("--song", required=True)
    parser.add_argument("--distribution-wav", type=Path, required=True)
    parser.add_argument("--approved-cover", type=Path, required=True)
    parser.add_argument("--lyric-sheet", type=Path, required=True)
    parser.add_argument("--vibe-summary", type=Path, required=True)
    parser.add_argument("--jacob-approved", action="store_true", required=True)
    args = parser.parse_args(argv)
    roles = {
        "distribution_wav": "distribution_master",
        "approved_cover": "approved_cover",
        "lyric_sheet": "lyric_sheet",
        "vibe_summary": "vibe_summary",
    }
    try:
        if not args.song.strip():
            raise ValueError("Aria must supply the song name.")
        files = {}
        for key, asset_type in roles.items():
            source = getattr(args, key).absolute()
            resolve_asset_type(source, asset_type)
            if not source.is_file() or not source.stat().st_size:
                raise ValueError(f"Missing or empty final item: {source}")
            files[key] = str(source)
        if len({Path(path).resolve(strict=True) for path in files.values()}) != len(roles):
            raise ValueError("Each release-pack role requires a distinct file.")
        if args.lyric_sheet.name.casefold() == args.vibe_summary.name.casefold():
            raise ValueError("The lyric sheet and vibe summary need distinct filenames.")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Aria handoff could not be prepared: {error}\n")
    print(json.dumps({"sender": "Aria", "song": args.song, "jacob_approved": True,
                      "files": files}, indent=2))


def release_pack_cli(argv):
    parser = argparse.ArgumentParser(
        prog="simone.py release-pack",
        description="File and package the four files Aria sends with Jacob's approval.",
    )
    parser.add_argument("--songs-root", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, help="JSON handoff explicitly sent by Aria")
    parser.add_argument("--song")
    parser.add_argument("--distribution-wav", type=Path)
    parser.add_argument("--approved-cover", type=Path)
    parser.add_argument("--lyric-sheet", type=Path)
    parser.add_argument("--vibe-summary", type=Path)
    parser.add_argument("--jacob-approved", action="store_true",
                        help="Confirm the handoff explicitly carries Jacob's approval.")
    parser.add_argument("--receipt-dir", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=LOCAL_DATABASE)
    args = parser.parse_args(argv)
    fields = ("distribution_wav", "approved_cover", "lyric_sheet", "vibe_summary")
    if args.handoff is not None:
        if args.song or args.jacob_approved or any(getattr(args, field) for field in fields):
            parser.error("Use --handoff on its own for the song, files, and approval.")
    elif not args.song or not args.jacob_approved or not all(getattr(args, field) for field in fields):
        parser.error("Supply --handoff or the song name, all four file paths, and --jacob-approved.")
    filed = []
    try:
        if args.handoff is not None:
            args.song, files = read_aria_handoff(args.handoff)
            for field, source in files.items():
                setattr(args, field, source)
        song_folder = existing_song_folder(args.songs_root, args.song)
        receipt_dir = args.receipt_dir.resolve(strict=True)
        if not receipt_dir.is_dir():
            raise ValueError("Receipt location must be an existing directory.")
        items = [
            ("distribution_master", args.distribution_wav),
            ("approved_cover", args.approved_cover),
            ("lyric_sheet", args.lyric_sheet),
            ("vibe_summary", args.vibe_summary),
        ]
        if len({path.resolve(strict=True) for _, path in items}) != 4:
            raise ValueError("Each release-pack role requires a distinct file.")
        if args.lyric_sheet.name.casefold() == args.vibe_summary.name.casefold():
            raise ValueError("The lyric sheet and vibe summary need distinct filenames.")
        for role, source in items:
            resolve_asset_type(source, role)
            folder = ASSET_FOLDERS[role]
            if not source.is_file() or not source.stat().st_size:
                raise ValueError(f"Missing or empty final item: {source}")
            if not (song_folder / folder).is_dir():
                raise ValueError(f"Missing catalog destination: {song_folder / folder}")
        if not (song_folder / "Release Pack").is_dir():
            raise ValueError(f"Missing catalog destination: {song_folder / 'Release Pack'}")
        verified = {}
        final_items = []
        for role, source in items:
            item = file_asset(source, args.songs_root, args.song, role)
            filed.append(item)
            item["receipt_path"] = str(save_pending_receipt(receipt_dir, item))
            relative = Path(item["local_path"]).relative_to(song_folder)
            final_items.append(relative)
            verified[relative.as_posix()] = item["sha256"]
        receipt = release_pack(args.songs_root, args.song, final_items, verified)
        receipt["filed_assets"] = filed
    except (OSError, RuntimeError, ValueError, BadZipFile, subprocess.TimeoutExpired) as error:
        if filed:
            print(json.dumps({"song": args.song, "filed_assets": filed}, indent=2))
        parser.exit(1, f"Release pack failed: {error}\n")
    try:
        log_local_assets(args.database, song_folder, filed, receipt["zip_path"])
        receipt["local_database"] = "logged"
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        receipt["local_database"] = "pending"
        print(json.dumps(receipt, indent=2))
        parser.exit(1, f"Release ZIP verified. Local database logging failed: {error}\n")
    print(json.dumps(receipt, indent=2))


def prepare_new_song_cli(argv):
    parser = argparse.ArgumentParser(
        prog="simone.py prepare-new-song",
        description="Create the folder tree for a confirmed new song.",
    )
    parser.add_argument("--songs-root", type=Path, required=True)
    parser.add_argument("--song", required=True, help="The confirmed new song name")
    args = parser.parse_args(argv)
    try:
        receipt = prepare_new_song(args.songs_root, args.song)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Song folder creation failed: {error}\n")
    print(json.dumps(receipt, indent=2))


def airtable_fields_cli(argv):
    parser = argparse.ArgumentParser(
        prog="simone.py airtable-fields",
        description="Prepare Airtable changes from verified filing receipts.",
    )
    parser.add_argument("--songs-root", type=Path, required=True)
    parser.add_argument("--song", required=True)
    parser.add_argument("--receipt", action="append", type=Path, required=True)
    parser.add_argument("--current-fields", type=Path,
                        help="JSON object with fields read from the existing Airtable song record")
    args = parser.parse_args(argv)
    try:
        song_folder = existing_song_folder(args.songs_root, args.song)
        current = (
            json.loads(args.current_fields.read_text(encoding="utf-8-sig"))
            if args.current_fields else None
        )
        if args.current_fields and current is None:
            raise ValueError("The current Airtable fields must be a JSON object.")
        receipts = [path.read_text(encoding="utf-8-sig") for path in args.receipt]
        fields = airtable_fields(song_folder, map(json.loads, receipts), current)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Airtable field preparation failed: {error}\n")
    print(json.dumps({"song": song_folder.name, "fields": fields}, indent=2))


def local_db_cli(argv):
    parser = argparse.ArgumentParser(
        prog="simone.py local-db",
        description="Initialize the local SQLite database and show its song records.",
    )
    parser.add_argument("--database", type=Path, default=LOCAL_DATABASE)
    args = parser.parse_args(argv)
    try:
        init_local_database(args.database)
        with closing(sqlite3.connect(args.database)) as db:
            db.row_factory = sqlite3.Row
            songs = [dict(row) for row in db.execute('SELECT * FROM songs ORDER BY "Song Name"')]
    except (OSError, sqlite3.Error) as error:
        parser.exit(1, f"Local database unavailable: {error}\n")
    print(json.dumps({"database": str(args.database.resolve()), "songs": songs}, indent=2))


def main():
    argv = sys.argv[1:]
    if argv[:1] == ["release-pack"]:
        release_pack_cli(argv[1:])
    elif argv[:1] == ["prepare-aria-handoff"]:
        prepare_aria_handoff_cli(argv[1:])
    elif argv[:1] == ["prepare-new-song"]:
        prepare_new_song_cli(argv[1:])
    elif argv[:1] == ["airtable-fields"]:
        airtable_fields_cli(argv[1:])
    elif argv[:1] == ["local-db"]:
        local_db_cli(argv[1:])
    else:
        filing_cli(argv)


if __name__ == "__main__":
    main()
