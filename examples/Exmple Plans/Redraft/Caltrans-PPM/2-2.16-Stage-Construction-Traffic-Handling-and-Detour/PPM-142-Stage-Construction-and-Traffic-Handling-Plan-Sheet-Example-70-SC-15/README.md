# PPM-142-Stage-Construction-and-Traffic-Handling-Plan-Sheet-Example-70-SC-15 -- redraft

Caltrans PPM example sheet **SC-15** (STAGE 2), redrafted as a RoadDraft file set named per the Caltrans CADD Users Manual. Source: `Sheets/Caltrans-PPM/2-2.16-Stage-Construction-Traffic-Handling-and-Detour/PPM-142-Stage-Construction-and-Traffic-Handling-Plan-Sheet-Example-70-SC-15.pdf`.

| File | What it holds |
|---|---|
| `0000000000bb01.rdraft` | **BB01** Master Topographic ("bb"): existing features -- the sheet's dotted linework (existing roads, railroad, fence, contours) and contour elevations. |
| `0000000000aa01.rdraft` | **AA01** Master Design, roadway ("aa"): alignment(s) A rebuilt from the centerline, ticks and station numbers, with stationing; the proposed roadway linework. References BB01. |
| `0000000000ma015.rdraft` | Sheet **SC-15**: references the base files through a 1" = 50' viewport (twist -90.380°); border, title block, notes, callouts, match lines, tables and symbols in sheet view. |
| `0000000000ma015.pdf` / `.dxf` / `.png` | Plot, CAD exchange, render |
| `0000000000ma015-overlay.png` | Check: published sheet blue, redraft red, black where they agree |

Callouts: 14 placed in sheet view with `place_callout` (0 at a stated station and offset of a rebuilt alignment, 12 at the element the published leader touches, 2 at a point).

## Notes

- No drainage is drawn on this sheet, so there is no AA02.
- The PDF's text layer is OCR and does not line up with the drawn lettering, so the lettering is kept as the drawn strokes (S-TEXT-* layers) and leaders as linework; the text layer is only read for the title block.
- The 14 notes with a leader are the exception: each was read off the published sheet into the sheet's config (`callouts`: its words, the box its lettering stands in, the points its leader touches) and is placed as a callout where its strokes and leader were.
- Coordinates: the example prints none; the model sits on a local datum (sheet centre at E 10,000 N 10,000), turned by the view twist set in the sheet's config.
- Text heights are the Caltrans values; RoadDraft's renderer draws a height as the font size, so the PNG/PDF lettering looks smaller than the Caltrans font.

Rebuild: `.venv/bin/python examples/ppm_redraft/run_ppm.py PPM-142` (pipeline: examples/ppm_redraft/README.md).
