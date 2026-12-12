# Carryover pitch package

| File | What it is |
|---|---|
| `Carryover-Pitch.pptx` | 13-slide deck in the app's colours, with speaker notes on key slides |
| `PITCH.md` | Slide-by-slide content and talk track, mapped to the rubric |
| `DEMO.md` | Live-demo run sheet (14 clicks, about 3 minutes), tested end to end |
| `Carryover-Flashcards.pdf` | 49 printable cards: slide cues, numbers and judge Q&A. Print double-sided, flip on the long edge |
| `FLASHCARDS.md` | Source text for the cards |
| `EVIDENCE.md` | Every statistic and quote, with its source and the date it was checked |
| `financial_model.py` | Market size, unit economics and 3-year projection. All assumptions are labelled |
| `HANDOFF.md` | Notes for whoever writes the spoken script |
| `demo-shots/` | Backup screenshots of every demo step, plus the text to paste during the demo |
| `build_deck.py`, `build_flashcards.py`, `demo_rehearsal.py` | Rebuild the deck and cards, and replay the demo automatically |

Rebuild after editing the numbers:
```bash
pip install python-pptx playwright && playwright install chromium
python docs/pitch/financial_model.py
python docs/pitch/build_deck.py
python docs/pitch/build_flashcards.py
```
