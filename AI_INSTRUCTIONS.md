# Product Image Folder — Naming & `details.txt` Guide

Instructions for any AI / session to process a product-image folder the **same way**
it was done here. Two tasks: **(1) rename images** and **(2) create `details.txt`**.

Work per **product folder**. A product folder is a top-level folder that contains
images (and matches a row in `Data.txt`). Skip utility/empty folders such as
`Clean Image`, `For Ads`, `For Price`.

---

## Task 1 — Rename images by type

Every image is renamed to:  `<Base> <type>.<ext>`

### Base name
- Normal folder → the **folder name** itself.
  e.g. `Avengers Pouch/…` → base `Avengers Pouch`
- **Nested** folder (a product whose designs live in sub-folders, e.g.
  `Big pu pouch silicon chain/Batman/…`) → base is **parent + subfolder**:
  `Big pu pouch silicon chain Batman`

### Type (decided by LOOKING at each image)
| type     | meaning |
|----------|---------|
| `normal` | standard hero / front product shot on a plain / white background |
| `side`   | side or angled profile view |
| `open`   | product shown opened (lid/cap off, zipper/flap open, interior/pages visible) |
| `table`  | styled / lifestyle scene — on a desk/table/surface with props or a setting |
| `mix`    | multiple units / colours / variants together, or a collage / feature-callout grid |
| `zoom`   | extreme close-up of a detail (logo, zipper, texture, print) |
| `size`   | image showing dimensions / measurements / scale reference |

If genuinely unsure between `normal` and `side`, prefer `normal` for front-facing shots.

### Numbering
- `normal` images → numbered: `<Base> 1`, `<Base> 2`, `<Base> 3`, … (sensible order)
- A type with **exactly one** image → bare label: `<Base> side`, `<Base> open`, …
- A type with **more than one** image → append numbers:
  `<Base> side 1`, `<Base> side 2`, `<Base> table 1`, `<Base> table 2`, …
- Keep the original file extension.

### How to rename safely
Use a **two-phase rename** to avoid name collisions:
1. Move every file to a unique temp name (`__tmp_1.ext`, `__tmp_2.ext`, …).
2. Move each temp file to its final `<Base> <type>` name.

### Locked files (Windows)
If a move/delete fails with **"Device or resource busy"**, the file is open in an
image viewer / Explorer preview. Skip it and report it; it can be renamed once the
viewer is closed. (Restarting Explorer may not release it — the Photos app,
`dllhost.exe` thumbnail surrogate, Windows Search, OneDrive, or antivirus can hold it.)

### Example (`Soft pouch with 2 pocket`)
```
Soft pouch with 2 pocket 1.png      (normal)
Soft pouch with 2 pocket 2.png      (normal)
Soft pouch with 2 pocket 3.png      (normal)
Soft pouch with 2 pocket side.png
Soft pouch with 2 pocket open.png
Soft pouch with 2 pocket table.png
Soft pouch with 2 pocket mix.png
Soft pouch with 2 pocket zoom.png
Soft pouch with 2 pocket size.png
```

---

## Task 2 — Create `details.txt`

Create a file named exactly **`details.txt`** inside **each product folder**
(for a nested product like `Big pu pouch silicon chain`, put ONE `details.txt` in
the **parent** folder — the subfolders are designs, not separate products).

### Exact format (keep these field labels, in this order)
```
Name: <Title Case name>
Price: <number>/piece
MOQ: <integer>
Delivery: Delivery anywhere
Delivery note: Delivery charges extra
Size: <size or blank>
Highlight: <what is visible, or blank>
Background: <main product colour(s), or blank>
Hindi name: <Devanagari>
Hindi feature: <Devanagari>
```

### Field rules
- **Name** — the product name in **Title Case** (capitalise each word). Keep unit
  suffixes as-is (`ml`, `A5`). Source: the matching `Data.txt` row / folder name.
- **Price** — the `Piece price` from `Data.txt`, digits only, as `<number>/piece`
  (strip the `₹`). Match the folder to its `Data.txt` row by product name.
- **MOQ** — based on the number of **distinct designs** in the folder
  (different colour / character / print = a different design; multiple photos of the
  same design count once). Then apply the floor rule below.
- **Delivery** / **Delivery note** — always the constant text shown above.
- **Size**
  - If a `size` image exists, **read it** and use its dimensions (e.g. `22cm x 15cm`,
    `22cm length`).
  - Else, if the name has a size token, use it (`A5`/`A6`/`A7`, or volume like
    `500ml`/`680ml`/`750ml`/`1000ml`).
  - Else leave **blank**.
- **Highlight** *(optional)* — short phrase of what is visible on the images
  (characters, features, materials).
- **Background** *(optional)* — the main background / dominant **colour** of the
  product design. If several designs, list the main colours.
- **Hindi name** / **Hindi feature** — natural Hindi in Devanagari; feature is a
  short descriptive phrase.

### MOQ rule (IMPORTANT)
MOQ must end up **greater than 3**.
1. Start with `design_count`.
2. While `design_count <= 3`, **multiply by 2** (repeat until it is > 3).
   - `1 → 2 → 4`
   - `2 → 4`
   - `3 → 6`
3. If `design_count > 3`, use it **unchanged** (`4 → 4`, `6 → 6`).

### Example `details.txt`
```
Name: A5 Fancy Mirror Sine Diary
Price: 185/piece
MOQ: 4
Delivery: Delivery anywhere
Delivery note: Delivery charges extra
Size: A5
Highlight:
Background:
Hindi name: मिरर शाइन डायरी
Hindi feature: चमकदार मिरर कवर
```

---

## Data source — `Data.txt`
Tab-separated with a header row. Relevant columns:
`Code`, `Name`, `Cartons`, `Loose`, `Piece price`, `Visible`.
Use **Name** to match folders and **Piece price** for the Price field.
Products in `Data.txt` without a matching image folder are ignored.

---

## Final deliverable — summary table
After processing, output one table with these columns:

`Name | MoQ | Size | Highlight | Background | Hindi name | Hindi feature`

— one row per product folder.

---

## Suggested workflow
1. List product folders (skip utility/empty ones).
2. For each folder: view every image; classify & **rename** (Task 1).
3. Count distinct designs → compute **MOQ**; read `size` image if present;
   pull price from `Data.txt`; write **`details.txt`** (Task 2).
4. Emit the final summary table.

Tip: process folders in parallel (one worker per folder) — each folder is independent.

---

## Task 3 — Distribute to target folders, then clean up (FINAL STEP)

After all renaming and every `details.txt` is done and verified, distribute the
work into the three target folders and remove the originals.

**Target folders:** `For Price`, `For Ads`, `Clean Image`

Steps:
1. **Copy** every product folder (all top-level folders EXCEPT the 3 targets) into
   **each** of the 3 target folders. Each target ends up holding a full copy of all
   product folders.
2. **Verify** the copies before deleting anything — every target must contain the
   exact same set of files/folders as the source. Watch out: if a target already
   held a stale older copy, `cp -r` will merge new files alongside the old ones —
   remove the product folder in the target first, then re-copy, so it mirrors the
   source exactly. Confirm identical file lists (not just counts).
3. **Delete** all the original product folders — keep ONLY the 3 target folders.
   Do NOT delete root files `Data.txt` or `AI_INSTRUCTIONS.md`.

Result — root contains only:
```
For Price/      (full copy of all product folders)
For Ads/        (full copy of all product folders)
Clean Image/    (full copy of all product folders)
Data.txt
AI_INSTRUCTIONS.md
```

⚠️ This step is destructive. Only run it once Tasks 1 & 2 are complete and the
copies are verified identical to the source.
