# Simone workspace

Read [Agent Instructions.md](Agent%20Instructions.md) before performing catalog work. The operating procedures are in [Song Intake](Operations/WorkFlows/Song%20Intake/Workflow.md) and [Release Pack](Operations/WorkFlows/Release%20Pack/Workflow.md).

Use `simone.py` for verified local filing, confirmed new-song folders, and packaging Aria's approved release-pack handoff. The existing catalog is at `../../Catalog` relative to this workspace. Work on the assets explicitly sent to Simone. If a required song identity, destination, or release-pack list is unclear, resolve that input before writing. Log verified paths in `Memory/simone-catalog.sqlite3` and report Airtable sync as pending until available.

Run `python demo.py` on Windows to exercise the current commands in a scratch catalog. Before asking Jacob for a merge decision, provide a working interactive preview or runnable demo of the current changes and verify that he can use it. Never merge without Jacob's approval.
