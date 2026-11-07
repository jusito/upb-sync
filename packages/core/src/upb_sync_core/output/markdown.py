"""Small HTML mapping; every emitted URL passes the link boundary."""

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString

from upb_sync_core.output import links

# A line or list item of nothing but removed links or empty list markers disappears (plan readability §6.1).
_ONLY_REMOVED = re.compile(r'\s*(-\s*)?(' + re.escape(links.REMOVED) + r'\s*)+|\s*-\s*')
# Plan moodle-coverage §6.1, §6.5 (D237, D242): H5P content and ViMP pages are only online
H5P = '[H5P-Inhalt – nur in PANDA]'
VIMP_ONLINE = '(ViMP-Video, nur online)'


def _parts(url):
    try:
        parts = urlsplit(urljoin(links.PANDA, url))
        return (parts.hostname or '').lower(), parts.path
    except ValueError:
        return '', ''


def markdown(html, register, local=None):
    """`local`: canonical URL → relative link to a local copy beside the output (e.g. the files of a quiz review,
    plan user-decisions §5.2); every other URL is canonical after spec §7.1."""
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select('script, style, svg, form, button, input, nav'):
        node.decompose()

    def destination(url):
        try:
            url = links.canonical(urljoin(links.PANDA, url), register)
        except ValueError:  # review round 2, MCR-R6: an unresolvable URL is a removed link, its label stays
            return links.REMOVED
        return (local or {}).get(url, url)

    def render(node):
        if isinstance(node, NavigableString):
            return links.replace_links(str(node), register)
        tag = node.name
        if tag == 'table':
            rows = [[render(c).strip().replace('|', '\\|') for c in row.find_all(['th', 'td'], recursive=False)]
                    for row in node.select('tr')]
            rows = [r for r in rows if r]
            if not rows:
                return ''
            result = '\n| '+' | '.join(rows[0])+' |\n| '+' | '.join('---' for _ in rows[0])+' |\n'
            return result+''.join('| '+' | '.join(row)+' |\n' for row in rows[1:])+'\n'
        text = ''.join(render(c) for c in node.children)
        if tag in ('a', 'iframe', 'video', 'source', 'img'):
            url = node.get('href') if tag == 'a' else node.get('src')
            if not url:
                return text
            host, path = _parts(url)
            if tag == 'iframe' and host in ('panda.uni-paderborn.de', 'panda.upb.de') and path == '/h5p/embed.php':
                return H5P
            url = destination(url)
            caption = links.replace_links(node.get('alt', ''), register)
            if isinstance(url, links.HostOnly):  # D232: label or alt text and the bare host, no link
                label = text.strip() if tag == 'a' else caption.strip()
                return f'{label} ({url})' if label else str(url)
            if tag == 'a' and host == 'videos.uni-paderborn.de' and path != '/media/embed':
                # without a label the link disappears like every removed link (RD16)
                return f'{text.strip()} {VIMP_ONLINE}' if text.strip() else ''
            label = text.strip() if tag == 'a' else (caption if 'alt' in node.attrs else '' if url == links.REMOVED else
                                                     'Bild' if tag == 'img' else 'Video')
            if url == links.REMOVED:
                return label  # the label without the link; without a label the link disappears (§6.1)
            return f'[{label or "Link"}]({url})'
        if tag in ('strong', 'b'):
            return '**'+text.strip()+'**'
        if tag in ('em', 'i'):
            return '*'+text.strip()+'*'
        if tag == 'code':
            return '`'+text+'`'
        if tag == 'pre':
            return '\n\n```\n'+links.replace_links(node.get_text(), register)+'\n```\n\n'
        if re.fullmatch(r'h[1-6]', tag or ''):
            return '\n\n'+'#'*int(tag[1])+' '+text.strip()+'\n\n'
        if tag == 'li':
            return '- '+text.strip()+'\n'
        if tag == 'br':
            return '\n'
        if tag in ('p', 'div', 'section', 'ul', 'ol', 'blockquote'):
            return '\n\n'+text.strip()+'\n\n'
        return text

    text = '\n'.join(line for line in render(soup).split('\n') if not _ONLY_REMOVED.fullmatch(line))
    return re.sub(r'\n{3,}', '\n\n', text).strip()+'\n'
