"""Local artwork, typography and small pieces of shared presentation."""
from base64 import b64encode
from functools import lru_cache
from html import escape
from pathlib import Path

ASSETS = Path(__file__).parent / 'assets'


@lru_cache(maxsize=None)
def asset(name):
    media_type = {'.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2'}[Path(name).suffix]
    return f'data:{media_type};base64,' + b64encode((ASSETS / name).read_bytes()).decode('ascii')


def styles(page, portrait=None):
    css = (ASSETS / 'carryover.css').read_text(encoding='utf-8')
    for name in ('mark.svg', 'dm-sans.woff2', 'newsreader.woff2', 'newsreader-italic.woff2'):
        css = css.replace(f'@{name}@', asset(name))
    css += (ASSETS / 'night.css').read_text(encoding='utf-8')
    # Only send the artwork needed by the active view, even on widget reruns.
    scenes = {
        'landing': {'trail': 'trail'}, 'signin': {'account-art': 'beacon'},
        'signup': {'account-art': 'ascent'},
        'c_overview': {'panorama': 'crossing', 'cover-art': 'cove'},
        'e_overview': {'panorama': 'harbour', 'cover-art': 'town'},
        'c_messages': {'letter': 'airmail'}, 'e_messages': {'letter': 'airmail'},
    }
    for var, scene in scenes.get(page, {}).items():
        night = 'night' if scene == 'trail' else scene + '-night'
        css += f':root {{ --{var}: url("{asset(scene + ".webp")}"); }}'
        css += f'@media (prefers-color-scheme: dark) {{ :root {{ --{var}: url("{asset(night + ".webp")}"); }} }}'
    if portrait in ('jordan', 'avery'):
        css += f':root {{ --portrait: url("{asset(portrait + ".webp")}"); }}'
    if page.startswith(('c_', 'e_')):
        css += (ASSETS / 'workspace.css').read_text(encoding='utf-8')
    return f'<style>{css}</style>'


# The four fictional firms have distinct marks; new firms use their own initial.
MARKS = {
    'c1': ('#1b3e31', '<path d="M4 28 14 5h7L11 28zM14 28 24 5h6L20 28zM23 28l5-11v11z"/>'),
    'c2': ('#2047ab', '<path d="M3 10q6-5 13-1t13-1v4q-6 5-13 1T3 14zm0 7q6-5 13-1t13-1v4q-6 5-13 1T3 21zm0 7q6-5 13-1t13-1v3q-6 5-13 1T3 27z"/>'),
    'c3': ('#a3412b', '<path d="M16 2 21 13 25 9 24 15 30 15 24 23 17 22 17 30 15 30 15 22 8 23 2 15 8 15 7 9 11 13Z"/>'),
    'c4': ('#eac05e', '<g fill="#462e18">' + ''.join(
        f'<ellipse cx="16" cy="9" rx="3" ry="7" transform="rotate({i*45} 16 16)"/>' for i in range(8)) + '</g>'),
}


def company_mark(company):
    mark = MARKS.get(company['id'])
    if not mark:
        return f'<span class="firm-icon">{escape(company["name"][:1].upper())}</span>'
    color, path = mark
    return (f'<span class="firm-icon" style="background:{color}"><svg aria-hidden="true" '
            f'viewBox="0 0 32 32" fill="#fff">{path}</svg></span>')


CHECK = ('<svg viewBox="0 0 20 20" role="img" aria-label="Verified employer" class="firm-check">'
         '<path fill="currentColor" d="M10 0l3 2 3.6.4L18 6l2 4-2 3-1.4 4-3.6.8L10 20l-3-2.2L3.4 17 2 13 0 10l2-4 1.4-3.6L7 2Z"/>'
         '<path fill="none" stroke="white" stroke-width="2" d="m5.5 10 3 3 6-6"/></svg>')


def job_heading(company, job):
    check = CHECK if company['verified'] else ''
    return (f'<div class="firm">{company_mark(company)}<span>{escape(company["name"])}</span>{check}</div>'
            f'<div class="role">{escape(job["title"])}</div>'
            '<div class="role-where">' + ' <i>·</i> '.join(escape(job[k]) for k in
                ('location', 'work_mode', 'employment_type')) + '</div>')
