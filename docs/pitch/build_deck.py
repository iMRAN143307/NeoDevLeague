"""Builds Carryover-Pitch.pptx. Numbers come from financial_model.py and screenshots from demo-shots/.

Usage: pip install python-pptx && python docs/pitch/build_deck.py
"""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import financial_model as fm  # noqa: E402

PAPER, INK, PINE, MUTED, FIELD, RULE = (RGBColor.from_string(x) for x in
                                         ('F3EEE3', '111111', '6B7F63', '55554F', 'E9E2D2', 'D8D0BF'))
WHITE, ACCENT = RGBColor(0xFF, 0xFF, 0xFF), RGBColor.from_string('C2410C')
SERIF, SANS = 'Georgia', 'Arial'
SHOTS = HERE / 'demo-shots'

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
W, H = prs.slide_width, prs.slide_height


def bg(slide, color=PAPER):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def box(slide, x, y, w, h, text='', size=18, color=INK, font=SANS, bold=False, align=PP_ALIGN.LEFT,
        anchor=MSO_ANCHOR.TOP, italic=False):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    lines = text if isinstance(text, list) else [text]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = line if isinstance(line, list) else [(line, {})] if isinstance(line, str) else [line]
        for r in runs:
            t, opts = (r, {}) if isinstance(r, str) else r
            run = p.add_run()
            run.text = t
            f = run.font
            f.name = opts.get('font', font)
            f.size = Pt(opts.get('size', size))
            f.bold = opts.get('bold', bold)
            f.italic = opts.get('italic', italic)
            f.color.rgb = opts.get('color', color)
        p.space_after = Pt(opts_space(size))
    return tb


def opts_space(size):
    return max(4, size * 0.45)


def rect(slide, x, y, w, h, fill=FIELD, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    return s


def header(slide, eyebrow, title, rubric=None):
    box(slide, Inches(0.7), Inches(0.45), Inches(9), Inches(0.4), eyebrow.upper(), size=12, color=PINE, bold=True)
    box(slide, Inches(0.7), Inches(0.8), Inches(11.9), Inches(0.9), title, size=30, font=SERIF)
    if rubric:
        box(slide, Inches(9.3), Inches(0.45), Inches(3.4), Inches(0.4), rubric, size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    line = slide.shapes.add_connector(1, Inches(0.7), Inches(1.75), W - Inches(0.7), Inches(1.75))
    line.line.color.rgb = RULE


def footer(slide, n, source=None):
    box(slide, Inches(0.7), H - Inches(0.5), Inches(4), Inches(0.3), 'Carryover · CHCI NeoDev', size=9, color=MUTED)
    box(slide, W - Inches(1.5), H - Inches(0.5), Inches(0.8), Inches(0.3), str(n), size=9, color=MUTED, align=PP_ALIGN.RIGHT)
    if source:
        box(slide, Inches(3.2), H - Inches(0.5), Inches(8.4), Inches(0.3), 'Sources: ' + source, size=8, color=MUTED)


def bullets(slide, x, y, w, h, items, size=20, gap=10):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        parts = it if isinstance(it, list) else [it]
        r0 = p.add_run()
        r0.text = '— '
        r0.font.size, r0.font.color.rgb, r0.font.name = Pt(size), PINE, SANS
        for part in parts:
            t, b = (part, False) if isinstance(part, str) else part
            r = p.add_run()
            r.text = t
            r.font.size, r.font.bold, r.font.name = Pt(size), b, SANS
            r.font.color.rgb = PINE if b else INK
        p.space_after = Pt(gap)
    return tb


def picture(slide, name, x, y, w=None, h=None, border=True):
    path = SHOTS / name
    pic = slide.shapes.add_picture(str(path), x, y, w, h)
    if border:
        pic.line.color.rgb = RULE
        pic.line.width = Pt(1)
    return pic


def crop(pic, left=0, top=0, right=0, bottom=0):
    pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = left, top, right, bottom


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def stat(slide, x, y, w, big, small, src=''):
    rect(slide, x, y, w, Inches(2.1), fill=WHITE, line=RULE)
    box(slide, x + Inches(0.2), y + Inches(0.15), w - Inches(0.4), Inches(0.9), big, size=40, font=SERIF, color=PINE)
    box(slide, x + Inches(0.2), y + Inches(1.0), w - Inches(0.4), Inches(0.9), small, size=13)
    if src:
        box(slide, x + Inches(0.2), y + Inches(1.7), w - Inches(0.4), Inches(0.3), src, size=9, color=MUTED)


S = fm.sprint_unit()
M = fm.market()
P = list(fm.projections().values())
U = fm.ltv_cac()
k = lambda v: f"${v / 1000:,.0f}K" if v < 1e6 else f"${v / 1e6:,.2f}M"  # noqa: E731

# 1 ─ title
s = prs.slides.add_slide(BLANK)
bg(s)
rect(s, 0, 0, Inches(5.6), H, fill=INK)
box(s, Inches(0.7), Inches(2.1), Inches(4.6), Inches(1.4), 'Carryover', size=60, font=SERIF, color=PAPER)
box(s, Inches(0.7), Inches(3.5), Inches(4.6), Inches(1.4), ['One paid audition.', 'More than one shot.'], size=24,
    font=SERIF, color=PAPER, italic=True)
box(s, Inches(0.7), Inches(5.3), Inches(4.6), Inches(0.5), 'Hire on evidence, not adjectives.', size=14, color=FIELD)
box(s, Inches(0.7), Inches(6.6), Inches(4.6), Inches(0.4), 'CHCI NeoDev · LinkedIn Destroy-athon', size=11, color=FIELD)
pic = picture(s, 'd00-landing.jpg', Inches(6.1), Inches(1.0), w=Inches(6.7))
crop(pic, bottom=0.25)
notes(s, '"Imagine five people do the same job interview task. One gets hired. The other four walk away with nothing: '
         'no pay, no feedback, and next week they do it all again for someone else. That\'s hiring on LinkedIn today. '
         'We\'re Carryover, and we fix it."')

# 2 ─ problem
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'The problem', 'Résumés are adjectives. AI writes them now.', 'Product / Idea')
cols = [('Candidates', 'Hours of unpaid take-home tests, then silence. Every rejection resets them to zero.'),
        ('Employers', 'Inboxes full of AI-written applications and profiles they can\'t verify.'),
        ('Both', 'A résumé is self-description: "detail-oriented", "team player". It proves nothing.')]
for i, (t, d) in enumerate(cols):
    x = Inches(0.7 + i * 4.05)
    rect(s, x, Inches(2.2), Inches(3.75), Inches(3.6), fill=WHITE, line=RULE)
    box(s, x + Inches(0.3), Inches(2.45), Inches(3.2), Inches(0.6), t, size=24, font=SERIF, color=PINE)
    box(s, x + Inches(0.3), Inches(3.2), Inches(3.2), Inches(2.4), d, size=17)
box(s, Inches(0.7), Inches(6.15), Inches(11.9), Inches(0.6),
    '"Ghosted by a company after finishing a 2kloc home assignment. It took me about 6h."  (Hacker News, 267 upvotes)',
    size=14, color=MUTED, italic=True)
footer(s, 2)
notes(s, '"Hiring runs on self-description. Detail-oriented, team player. AI now writes those words for everyone, '
         'so they\'ve stopped meaning anything."')

# 3 ─ evidence
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'LinkedIn\'s weakness · evidence', 'Fake jobs. Fake candidates. Same platform.', 'Product / Idea: evidence')
stat(s, Inches(0.7), Inches(2.1), Inches(2.85), '70%', 'of companies that posted fake jobs put them on LinkedIn',
     'Resume Builder, 2024')
stat(s, Inches(3.75), Inches(2.1), Inches(2.85), '40%', 'of companies posted a fake job listing in the past year',
     'Resume Builder, 2024')
stat(s, Inches(6.8), Inches(2.1), Inches(2.85), '17%', 'of job posts on Greenhouse (Q2 2025) were never meant to be filled',
     'Greenhouse via CNBC')
stat(s, Inches(9.85), Inches(2.1), Inches(2.8), '1 in 4', 'candidate profiles worldwide will be fake by 2028',
     'Gartner, Jul 2025')
rect(s, Inches(0.7), Inches(4.6), Inches(11.95), Inches(1.6), fill=INK)
box(s, Inches(1.0), Inches(4.75), Inches(11.4), Inches(1.4),
    [[('It\'s now the law. ', {'bold': True, 'color': PAPER, 'size': 20}),
      ('Since 1 Jan 2026, Ontario employers with 25+ staff must say whether a posted job is real and update '
       'interviewed applicants within 45 days. About half of job seekers say they\'ve been ghosted.',
       {'color': PAPER, 'size': 18})]], anchor=MSO_ANCHOR.MIDDLE)
footer(s, 3, 'resumebuilder.com (Jun 2024, n=649) · CNBC 7 Aug 2025 · Gartner press release 31 Jul 2025')
notes(s, 'Lead with the 70%. That is the LinkedIn-specific number. "This isn\'t a feeling. Ontario had to pass a law about it this year."')

# 4 ─ voices
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'In their own words', 'Companies are already saying it out loud.', 'Product / Idea: evidence')
quotes = [('"…we\'ve been inundated with AI-generated applicants. 404 LinkedIn profiles, near-copies of known real '
           'applicants, no-show interviews, artificial voices."',
           'A hiring company · Hacker News, Sep 2025'),
          ('"I fixed what LinkedIn couldn\'t, no more unqualified applicants."',
           'A founder who built a product around LinkedIn\'s gap · Oct 2025'),
          ('"LinkedIn has an obvious problem with ghost job postings."', 'Job seeker · Hacker News, Jul 2026')]
y = Inches(2.05)
for q, who in quotes:
    rect(s, Inches(0.7), y, Inches(0.08), Inches(1.15), fill=PINE)
    box(s, Inches(1.0), y - Inches(0.05), Inches(11.4), Inches(0.9), q, size=19 if len(q) > 120 else 22, font=SERIF, italic=True)
    box(s, Inches(1.0), y + Inches(0.85), Inches(11), Inches(0.35), who, size=12, color=MUTED)
    y += Inches(1.45)
box(s, Inches(0.7), Inches(6.35), Inches(11.9), Inches(0.5),
    [[('The advice they got: ', {'bold': True, 'color': PINE}), ('make applicants complete a short task first. '
      'That\'s Carryover, except we pay people for it.', {})]], size=16)
footer(s, 4, 'news.ycombinator.com/item?id=45270331 · 45714243 · 48884204')
notes(s, 'Read the first quote slowly. Point out "404 LinkedIn profiles". Then: "Notice what the hiring company was told to do."')

# 5 ─ why LinkedIn won't fix it
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'Why the incumbent won\'t fix it', 'The problem is LinkedIn\'s business model.', 'Product / Idea: incentive')
box(s, Inches(0.7), Inches(2.1), Inches(5.5), Inches(1.3), f'US${fm.LINKEDIN_REVENUE_FY26_USD / 1e9:.1f}B', size=66,
    font=SERIF, color=PINE)
box(s, Inches(0.7), Inches(3.45), Inches(5.5), Inches(1.4),
    'LinkedIn revenue, FY2026 (+11%). Microsoft says it depends on "member engagement".', size=16, color=MUTED)
bullets(s, Inches(6.6), Inches(2.15), Inches(6.0), Inches(4.2), [
    [('LinkedIn earns ', False), ('more', True), (' when there are more applications, more scrolling and more Premium upsells.', False)],
    [('A ghost job costs LinkedIn\'s customer ', False), ('nothing', True), ('.', False)],
    [('Carryover earns only when an employer ', False), ('funds a real Sprint', True), (' up front.', False)],
    [('On Carryover, a fake job costs the employer real money, so it doesn\'t get posted.', False)]], size=19, gap=14)
footer(s, 5, 'Microsoft 2026 Annual Report')

# 6 ─ product
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'The product', 'Five mechanisms LinkedIn doesn\'t have.', 'Product / Idea: solution')
mech = [('Paid Sprint', 'A 4-hour real task. Funded before it opens. Every submission is paid.'),
        ('Curveball', 'The same twist hits everyone mid-task. It shows how you adapt.'),
        ('Blind review', '"Candidate Ochre". No name, school or photo. Rubric locked in advance.'),
        ('Proof Card', 'The reviewed work becomes yours, even if you\'re rejected. Reuse it anywhere it\'s accepted.'),
        ('Mutual Reveal', 'Names and messaging unlock only when both sides agree.')]
y = Inches(2.0)
for i, (t, d) in enumerate(mech):
    box(s, Inches(0.7), y, Inches(0.6), Inches(0.6), f'0{i + 1}', size=20, font=SERIF, color=PINE)
    box(s, Inches(1.3), y, Inches(2.2), Inches(0.5), t, size=19, bold=True)
    box(s, Inches(3.4), y + Inches(0.02), Inches(3.6), Inches(0.8), d, size=13)
    y += Inches(0.86)
pic = picture(s, 'd11-proof-card.jpg', Inches(7.3), Inches(2.0), w=Inches(5.35))
crop(pic, top=0.12, bottom=0.18)
box(s, Inches(7.3), Inches(6.25), Inches(5.35), Inches(0.65),
    'Also: salary required · listings expire after 14 days · public on-time record · courses for skill gaps · no feed', size=12, color=MUTED)
footer(s, 6)

# 7 ─ comparison
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'LinkedIn vs Carryover', 'Why each side switches.', 'Product / Idea: incentive to switch')
rows = [('', 'LinkedIn', 'Carryover'),
        ('First impression', 'Résumé, keywords, connections', 'Blind, paid work sample'),
        ('Candidate\'s time', 'Unpaid tests, often ghosted', 'Paid for every submitted Sprint'),
        ('After rejection', 'Nothing', 'A Proof Card you reuse elsewhere'),
        ('Ghost jobs', '70% of fake-job posters use it', 'Sprints are funded; listings expire'),
        ('Salary', 'Optional', 'Required on every listing'),
        ('Bias', 'Name, photo, school up front', 'Hidden until Mutual Reveal'),
        ('Feed', 'Engagement algorithm', 'None, hiring only'),
        ('Employer cost', 'Recruiter Lite ~US$170/mo*', '$19.99/mo + $30 per Sprint seat')]
tbl = s.shapes.add_table(len(rows), 3, Inches(0.7), Inches(1.95), Inches(11.95), Inches(3.95)).table
tbl.columns[0].width, tbl.columns[1].width, tbl.columns[2].width = Inches(2.9), Inches(4.4), Inches(4.65)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        cell.fill.solid()
        cell.fill.fore_color.rgb = PINE if r == 0 else (FIELD if c == 2 else WHITE)
        para = cell.text_frame.paragraphs[0]
        f = para.runs[0].font if para.runs else para.font
        f.size, f.name = Pt(14 if r else 15), SANS
        f.bold = r == 0 or c == 0
        f.color.rgb = PAPER if r == 0 else (PINE if c == 2 else INK)
        cell.margin_top = cell.margin_bottom = Inches(0.05)
box(s, Inches(0.7), Inches(6.08), Inches(11.9), Inches(0.85),
    [[('Candidates switch: ', {'bold': True, 'color': PINE}), ('get paid, keep the work, get a decision.', {})],
     [('Employers switch: ', {'bold': True, 'color': PINE}), ('real evidence instead of AI spam, at a fraction of the price.', {})]],
    size=14)
footer(s, 7, '*reported 2026 third-party pricing; LinkedIn publishes no list price')

# 8 ─ demo
s = prs.slides.add_slide(BLANK)
bg(s, INK)
box(s, Inches(0.7), Inches(0.6), Inches(6), Inches(0.4), 'LIVE DEMO', size=12, color=FIELD, bold=True)
box(s, Inches(0.7), Inches(1.0), Inches(5.4), Inches(2.6), 'Rejected at company one. Interviewed at company two. Same work.',
    size=34, font=SERIF, color=PAPER)
steps = ['Paid Sprint + Curveball', 'Blind review → not selected', 'Proof Card kept', 'Apply With Existing Proof',
         'Mutual Reveal → interview']
bullets_tb = bullets(s, Inches(0.7), Inches(3.9), Inches(5.3), Inches(3), steps, size=17, gap=8)
for p in bullets_tb.text_frame.paragraphs:
    for r in p.runs:
        r.font.color.rgb = PAPER
picture(s, 'd04-curveball.jpg', Inches(6.4), Inches(0.7), w=Inches(6.3))
picture(s, 'd13-ready-to-apply.jpg', Inches(7.4), Inches(4.0), w=Inches(5.3))
notes(s, 'Switch to the two browser windows. Follow DEMO.md exactly. Backup screenshots are in demo-shots/ (d01 to d20).')

# 9 ─ market
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'Market', 'Sized from real business counts.', 'Financials / Market')
cx, cy = Inches(3.6), Inches(4.45)
for r, col, lab in ((2.3, FIELD, ''), (1.5, RGBColor.from_string('C5CCB9'), ''), (0.62, PINE, '')):
    rect(s, cx - Inches(r), cy - Inches(r), Inches(2 * r), Inches(2 * r), fill=col, shape=MSO_SHAPE.OVAL)
box(s, cx - Inches(1.2), cy - Inches(2.15), Inches(2.4), Inches(0.5), 'TAM', size=14, bold=True, color=PINE, align=PP_ALIGN.CENTER)
box(s, cx - Inches(1.2), cy - Inches(1.35), Inches(2.4), Inches(0.5), 'SAM', size=14, bold=True, color=PINE, align=PP_ALIGN.CENTER)
box(s, cx - Inches(0.6), cy - Inches(0.25), Inches(1.2), Inches(0.5), 'SOM', size=14, bold=True, color=PAPER, align=PP_ALIGN.CENTER)
rows = [('TAM', f"${M['tam'] / 1e6:,.0f}M / yr", f"{fm.CANADA_SMALL_EMPLOYERS:,} Canadian small employers × ${M['annual_sub']:,.0f}/yr"),
        ('SAM', f"${M['sam'] / 1e6:,.0f}M / yr", f"{fm.ONTARIO_SMALL_EMPLOYERS:,} Ontario small employers × ${M['annual_sub']:,.0f}/yr"),
        ('SOM', f"{M['som_customers']:,} employers", f"by Year 3, only {M['som_share_of_ontario']:.2%} of Ontario's small employers")]
y = Inches(2.25)
for t, big, small in rows:
    box(s, Inches(6.8), y, Inches(1.0), Inches(0.5), t, size=14, bold=True, color=PINE)
    box(s, Inches(7.8), y - Inches(0.12), Inches(4.9), Inches(0.7), big, size=32, font=SERIF)
    box(s, Inches(7.8), y + Inches(0.6), Inches(4.9), Inches(0.5), small, size=13, color=MUTED)
    y += Inches(1.35)
box(s, Inches(6.8), Inches(6.25), Inches(5.9), Inches(0.5), 'Subscriptions only. Sprint fees come on top.', size=13, italic=True, color=MUTED)
footer(s, 9, 'ISED Key Small Business Statistics 2025 (firms with 1–99 employees)')

# 10 ─ first users
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'Go to market', 'Start where LinkedIn is weakest.', 'Financials / Market: first users')
cards = [('First employers', 'Small Waterloo Region logistics, dispatch, warehouse and support teams. Work is testable in 4 hours, and '
          'Recruiter pricing is built for big companies.'),
         ('First candidates', 'Waterloo, Laurier and Conestoga students and new grads with skills but no connections. The $100 '
          'stipend is the acquisition channel.'),
         ('The wedge', 'Three local businesses accept the same Dispatch Sprint, so one Proof Card opens three doors.')]
for i, (t, d) in enumerate(cards):
    x = Inches(0.7 + i * 4.05)
    rect(s, x, Inches(2.05), Inches(3.75), Inches(2.6), fill=WHITE, line=RULE)
    box(s, x + Inches(0.25), Inches(2.2), Inches(3.3), Inches(0.5), t, size=20, font=SERIF, color=PINE)
    box(s, x + Inches(0.25), Inches(2.8), Inches(3.3), Inches(1.8), d, size=14)
path = [('Y1', 'Waterloo Region pilot'), ('Y2', 'Ontario'), ('Y3', 'Canada'), ('Next', 'US states writing ghost-job laws')]
for i, (yv, lab) in enumerate(path):
    x = Inches(0.7 + i * 3.05)
    rect(s, x, Inches(5.1), Inches(2.85), Inches(1.15), fill=INK if i < 3 else FIELD)
    box(s, x + Inches(0.2), Inches(5.15), Inches(2.5), Inches(0.5), yv, size=14, bold=True, color=PAPER if i < 3 else PINE)
    box(s, x + Inches(0.2), Inches(5.55), Inches(2.5), Inches(0.7), lab, size=15, color=PAPER if i < 3 else INK)
footer(s, 10, 'Ghost-job bills: New York, New Jersey, Pennsylvania (2026)')

# 11 ─ business model
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'Business model', 'Candidates never pay to be considered.', 'Financials: price, cost, margin')
plans = [('Candidate', '$0'), ('Plus', f'${fm.PLUS_MONTH}'), ('Recruiter', f'${fm.RECRUITER_MONTH}'),
         ('Enterprise Starter', f'${fm.ENTERPRISE_MONTH}')]
for i, (n, pr) in enumerate(plans):
    x = Inches(0.7 + i * 1.62)
    rect(s, x, Inches(2.05), Inches(1.5), Inches(1.5), fill=PINE if n == 'Recruiter' else WHITE, line=RULE)
    box(s, x + Inches(0.1), Inches(2.15), Inches(1.3), Inches(0.6), n, size=12, bold=True, color=PAPER if n == 'Recruiter' else MUTED)
    box(s, x + Inches(0.1), Inches(2.65), Inches(1.3), Inches(0.7), pr, size=26, font=SERIF, color=PAPER if n == 'Recruiter' else INK)
box(s, Inches(0.7), Inches(3.65), Inches(6.4), Inches(0.4), 'CAD per month · pilot pricing', size=11, color=MUTED)
box(s, Inches(0.7), Inches(4.2), Inches(6.3), Inches(0.5), 'One Sprint · 5 candidates · 4 hours', size=18, bold=True, color=PINE)
seg = [(S['candidates_receive'], 'To candidates', PINE, PAPER), (S['contribution'], 'Contribution', RGBColor.from_string('A3B09A'), PAPER),
       (S['direct_cost'], 'Direct cost', FIELD, INK)]
x = Inches(0.7)
for amt, lab, col, tc in seg:
    w = Inches(6.3 * amt / S['employer_pays'])
    rect(s, x, Inches(4.75), w, Inches(0.9), fill=col)
    box(s, x + Inches(0.05), Inches(4.8), w - Inches(0.1), Inches(0.85), f'${amt}', size=16, color=tc, bold=True,
        anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
    x += w
box(s, Inches(0.7), Inches(5.75), Inches(6.3), Inches(0.9),
    [f"Employer pays ${S['employer_pays']}: ${S['candidates_receive']} to five candidates (dark), our "
     f"${S['platform_revenue']} fee = ${S['contribution']} contribution (mid) + ${S['direct_cost']} direct cost (light).",
     f"Contribution margin on the fee: {S['margin']:.0%}."], size=13)
stat(s, Inches(7.6), Inches(2.05), Inches(5.05), f"{U['ratio']:.1f}×",
     f"LTV ${U['ltv']:,.0f} vs CAC ${U['cac']}, paid back in about {U['payback_months']:.0f} months", 'Assumes 4% monthly churn, 2 Sprints/yr')
stat(s, Inches(7.6), Inches(4.4), Inches(5.05), '~80%', 'gross margin on subscriptions (20% direct-cost assumption)',
     'Hosting, storage, support, card fees')
footer(s, 11, 'financial_model.py: assumptions are labelled; nothing here is actual revenue')

# 12 ─ projections
s = prs.slides.add_slide(BLANK)
bg(s)
header(s, 'Three-year projection', 'Break-even in Year 3. Candidates paid first.', 'Financials: realistic and appealing')
cd = CategoryChartData()
cd.categories = ['Y1 · Waterloo', 'Y2 · Ontario', 'Y3 · Canada']
cd.add_series('Carryover revenue', [round(p['revenue']) for p in P])
cd.add_series('Paid to candidates', [round(p['stipends_paid']) for p in P])
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.7), Inches(2.0), Inches(6.9), Inches(4.7), cd)
ch = gf.chart
ch.has_legend = True
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(12)
ch.value_axis.has_major_gridlines = False
ch.value_axis.tick_labels.font.size = Pt(10)
ch.value_axis.tick_labels.number_format = '$#,##0'
ch.value_axis.tick_labels.number_format_is_linked = False
ch.category_axis.tick_labels.font.size = Pt(12)
for ser, col in zip(ch.plots[0].series, (PINE, RGBColor.from_string('B9B2A0'))):
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = col
pl = ch.plots[0]
pl.has_data_labels = True
pl.data_labels.number_format = '$#,##0'
pl.data_labels.number_format_is_linked = False
pl.data_labels.font.size = Pt(10)
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
rows = [('', 'Y1', 'Y2', 'Y3'),
        ('Paying employers', *[f"{y['recruiters']:,}" for y in fm.YEARS.values()]),
        ('Sprints run', *[f"{y['sprints']:,}" for y in fm.YEARS.values()]),
        ('Revenue', *[k(p['revenue']) for p in P]),
        ('Gross margin', *[f"{p['gross_margin']:.0%}" for p in P]),
        ('Operating result', *[('−' if p['operating'] < 0 else '+') + k(abs(p['operating'])) for p in P]),
        ('Paid to candidates', *[k(p['stipends_paid']) for p in P])]
tbl = s.shapes.add_table(len(rows), 4, Inches(7.9), Inches(2.1), Inches(4.75), Inches(3.6)).table
tbl.columns[0].width = Inches(2.05)
for c in (1, 2, 3):
    tbl.columns[c].width = Inches(0.9)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        cell.fill.solid()
        cell.fill.fore_color.rgb = PINE if r == 0 else (FIELD if row[0] in ('Revenue', 'Operating result') else WHITE)
        para = cell.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.RIGHT
        f = para.runs[0].font if para.runs else para.font
        f.size, f.name, f.bold = Pt(13), SANS, r == 0 or c == 0
        f.color.rgb = PAPER if r == 0 else INK
box(s, Inches(7.9), Inches(5.95), Inches(4.75), Inches(0.8),
    f"Year-1 costs: ${fm.YEARS['Year 1 · Waterloo Region pilot']['opex'] / 1000:,.0f}K (build, legal review, campus outreach)",
    size=12, color=MUTED)
footer(s, 12, 'financial_model.py · average paying customers per year · CAD')
notes(s, '"By year three we\'ve paid candidates more than we\'ve earned ourselves. That\'s the point."')

# 13 ─ close
s = prs.slides.add_slide(BLANK)
bg(s, INK)
box(s, Inches(1.0), Inches(2.0), Inches(11.3), Inches(2.2), ['You didn\'t get the job.', 'You shouldn\'t lose the work.'],
    size=48, font=SERIF, color=PAPER)
box(s, Inches(1.0), Inches(4.6), Inches(11.3), Inches(1.0),
    'Every Sprint is funded. Every candidate is paid. Every piece of work is kept.', size=20, color=FIELD)
box(s, Inches(1.0), Inches(6.2), Inches(11.3), Inches(0.5), 'Carryover · One paid audition. More than one shot.', size=14,
    color=FIELD, italic=True)
notes(s, '"LinkedIn connects a billion people and still can\'t tell you whether a job is real. Carryover can, because every '
         'Sprint is funded, every candidate is paid, and every piece of work is kept. Thank you."')

out = HERE / 'Carryover-Pitch.pptx'
prs.save(out)
print('saved', out.name, len(prs.slides), 'slides')
