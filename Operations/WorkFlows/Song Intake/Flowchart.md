# Song Intake Workflow — Flowchart

See [Workflow.md](Workflow.md) for the current draft and open decisions. See [Song-Intake-Flowchart.pdf](Song-Intake-Flowchart.pdf) for the print version.

```mermaid
flowchart TD
    A["Jacob or another PRIM8 agent explicitly sends an asset"] --> B["Validate the file and identify its role and song"]
    B --> C{"Asset and destination verified?"}
    C -- No --> X["Preserve the source and report what needs resolution"]
    C -- Yes --> D["Reuse an identical filed asset or copy and verify the submission"]
    D --> E{"Filed asset verified?"}
    E -- No --> X
    E -- Yes --> F["Log asset details and local path in Airtable"]
    F --> G{"Airtable entry verified?"}
    G -- No --> H["Report filed, logging pending"]
    H -- Retry using verified path --> F
    G -- Yes --> I["Report verified filing and logging"]
```
