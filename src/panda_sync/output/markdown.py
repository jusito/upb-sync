"""Kleine HTML-Abbildung; sämtliche ausgegebenen URLs gehen durch die Linkgrenze."""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString

from panda_sync.output import links


def markdown(html, register):
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.select('script, style, svg, form, button, input, nav'):
        node.decompose()

    def destination(url):
        return links.canonical(urljoin(links.PANDA, url), register)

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
            url = destination(url)
            if url == links.REMOVED:
                return links.REMOVED
            label = text.strip() if tag == 'a' else node.get('alt', 'Bild' if tag == 'img' else 'Video')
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

    return re.sub(r'\n{3,}', '\n\n', render(soup)).strip()+'\n'
