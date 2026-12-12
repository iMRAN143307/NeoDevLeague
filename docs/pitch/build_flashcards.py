"""Builds Carryover-Flashcards.html (and .pdf if Playwright is installed) from FLASHCARDS.md.

Layout: US Letter, 6 cards per sheet (2 x 3). Fronts on odd pages, backs on even pages, mirrored left/right
so that double-sided printing (flip on long edge) lines each back up behind its front.
Usage: python docs/pitch/build_flashcards.py
"""
import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / 'FLASHCARDS.md'
PER_PAGE, COLS = 6, 2


def inline(s):
    s = html.escape(s.strip())
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'\*(.+?)\*', r'<i>\1</i>', s)
    return s


def parse():
    text = SRC.read_text(encoding='utf-8')
    cards = []
    sections = re.split(r'^## ', text, flags=re.M)[1:]
    for sec in sections:
        title, _, body = sec.partition('\n')
        deck = title.split('·')[0].strip()
        label = title.split('·', 1)[1].strip() if '·' in title else title
        if '|' in body:  # table deck
            for line in body.splitlines():
                cells = [c.strip() for c in line.strip().strip('|').split('|')]
                if len(cells) == 2 and cells[0] not in ('Front', '') and not set(cells[0]) <= set('-'):
                    cards.append(dict(deck=deck, label=label, front=inline(cells[0]), back=f'<p>{inline(cells[1])}</p>'))
            continue
        for block in re.split(r'^\*\*', body, flags=re.M)[1:]:
            head, _, rest = block.partition('**')
            rest = rest.strip()
            bullets = [b[2:] for b in rest.splitlines() if b.startswith('- ')]
            if bullets:
                back = '<ul>' + ''.join(f'<li>{inline(b)}</li>' for b in bullets) + '</ul>'
            else:
                back = '<p>' + inline(' '.join(rest.split())) + '</p>'
            cards.append(dict(deck=deck, label=label, front=inline(head), back=back))
    return cards


CSS = """
@page { size: Letter; margin: 0.35in; }
* { box-sizing: border-box; }
body { margin: 0; font-family: 'DM Sans', Helvetica, Arial, sans-serif; color: #122e24; }
.sheet { display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: 3.38in; gap: 0; width: 7.8in;
         page-break-after: always; }
.card { border: 1px dashed #b9bdb2; padding: .28in .3in; display: flex; flex-direction: column; overflow: hidden; }
.front { background: #faf9f3; justify-content: center; }
.front .tag { font-size: 8.5pt; letter-spacing: .14em; text-transform: uppercase; color: #53635a; margin-bottom: .14in; }
.front .q { font-family: Georgia, 'Newsreader', serif; font-size: 19pt; line-height: 1.18; }
.front .mark { margin-top: auto; font-size: 8pt; color: #194635; letter-spacing: .08em; }
.back { background: #fff; font-size: 10.6pt; line-height: 1.38; }
.back .tag { font-size: 8pt; letter-spacing: .14em; text-transform: uppercase; color: #194635; margin-bottom: .08in; }
.back ul { margin: 0; padding-left: 1.05em; } .back li { margin-bottom: .06in; } .back p { margin: 0; }
.back b { color: #194635; }
.blank { border: 1px dashed transparent; }
"""


def build():
    cards = parse()
    pages = []
    for i in range(0, len(cards), PER_PAGE):
        chunk = cards[i:i + PER_PAGE]
        chunk += [None] * (PER_PAGE - len(chunk))
        fronts = ''.join(
            '<div class="card blank"></div>' if c is None else
            f'<div class="card front"><div class="tag">{c["deck"]} · {html.escape(c["label"])} · {i + k + 1}</div>'
            f'<div class="q">{c["front"]}</div><div class="mark">CARRYOVER</div></div>'
            for k, c in enumerate(chunk))
        rows = [chunk[r:r + COLS] for r in range(0, PER_PAGE, COLS)]
        mirrored = [c for row in rows for c in reversed(row)]
        backs = ''.join(
            '<div class="card blank"></div>' if c is None else
            f'<div class="card back"><div class="tag">{c["front"]}</div>{c["back"]}</div>' for c in mirrored)
        pages.append(f'<div class="sheet">{fronts}</div><div class="sheet">{backs}</div>')
    doc = f'<!doctype html><html><head><meta charset="utf-8"><title>Carryover flash cards</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
    out = HERE / 'Carryover-Flashcards.html'
    out.write_text(doc, encoding='utf-8')
    print(f'{len(cards)} cards -> {out.name}')
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('Playwright not installed: open the HTML and print to PDF (double-sided, flip on long edge).')
        return
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(out.as_uri())
        pg.pdf(path=str(HERE / 'Carryover-Flashcards.pdf'), format='Letter', print_background=True,
               margin=dict(top='0.35in', bottom='0.35in', left='0.35in', right='0.35in'))
        b.close()
    print('-> Carryover-Flashcards.pdf')


if __name__ == '__main__':
    build()
