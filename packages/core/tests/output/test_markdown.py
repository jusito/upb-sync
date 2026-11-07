import secrets
import pytest

from upb_sync_core.output.markdown import markdown
from upb_sync_core.secret.register import SecretRegister


def test_format_and_each_link_canonical():
    register = SecretRegister()
    secret = secrets.token_hex(12)
    register.remember(secret)
    html = f'<h2>Aufgabe</h2><p>Ein <strong>wichtiger</strong> Text.</p><ul><li>eins</li><li>zwei</li></ul><p><a href="https://panda.uni-paderborn.de/course/view.php?id=980011&amp;sesskey={secret}">Kurs</a><a href="https://videos.uni-paderborn.de/media/embed?key={secret}">Video</a><a href="https://paul.uni-paderborn.de/?ARGUMENTS={secret}">PAUL</a></p><script>verboten</script>'
    result = markdown(html, register)
    assert '## Aufgabe' in result and '**wichtiger**' in result
    assert '- eins' in result and '- zwei' in result
    assert '(https://panda.uni-paderborn.de/course/view.php?id=980011)' in result
    assert result.count('[Link entfernt]') == 0 and 'VideoPAUL' in result  # labels without the removed links
    assert secret not in result and 'verboten' not in result


def test_raw_text_urls_images_tables_and_relative_links():
    result = markdown('<p>https://paul.uni-paderborn.de/abc</p><img src="/pluginfile.php/960001/mod_page/content/0/grafik.png"><table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table><a href="javascript:alert(1)">x</a>', SecretRegister())
    assert result.count('[Link entfernt]') == 0 and 'paul' not in result and 'x' in result.splitlines()
    assert 'https://panda.uni-paderborn.de/pluginfile.php/' in result
    assert '| 1 | 2 |' in result



# Plan moodle-coverage §6.1, §6.5, §7.1 (D232, D237, D242; MC22, MC27, MC28)

def test_h5p_placeholder_mc27():
    html = ('<p>Vorher</p><iframe src="https://panda.uni-paderborn.de/h5p/embed.php?url=https%3A%2F%2Fpanda.uni-paderborn.de'
            '%2Fpluginfile.php%2F1%2Fmod_page%2Fcontent%2F0%2Fquiz.h5p" alt="Quiz"></iframe>'
            '<iframe src="/h5p/embed.php?url=x"></iframe>')
    assert markdown(html, SecretRegister()) == 'Vorher\n\n[H5P-Inhalt – nur in PANDA][H5P-Inhalt – nur in PANDA]\n'


@pytest.mark.parametrize("label, expected", [("Einführung", "Einführung (ViMP-Video, nur online)"),
                                             ("", "")])  # without a label it disappears (RD16)
def test_vimp_link_mc22(label, expected):
    html = f'<p><a href="https://videos.uni-paderborn.de/video/Einfuehrung/{secrets.token_hex(16)}">{label}</a></p>'
    assert markdown(html, SecretRegister()) == expected + '\n'


HOST = 'www.upb.de'
DROPPED = ('ProbeToken', '/a/', 'T)', 'download')


@pytest.mark.parametrize("scheme", ["https://", "HTTPS://"])
@pytest.mark.parametrize("html, expected", [
    ('<a href="{u}/studium/vorlesungsverzeichnis">Vorlesungsverzeichnis</a>', 'Vorlesungsverzeichnis (www.upb.de)'),
    ('<a href="{u}/a/T"></a>', 'www.upb.de'),
    ('<a href="{u}/a/T">{u}/download/(ProbeToken)</a>', 'www.upb.de (www.upb.de)'),  # (a) label with the URL
    ('<p>Text {u}/download/(ProbeToken) und ({u}/a/T).</p>', 'Text www.upb.de und (www.upb.de).'),  # (b)
    ('<p>&lt;{u}/a/T&gt;, {u}/a/T,</p>', '<www.upb.de>, www.upb.de,'),  # (b) autolink
    ('<img src="{u}/a/T.png" alt="Plan {u}/a/T">', 'Plan www.upb.de (www.upb.de)'),  # (c), (e)
    ('<img src="{u}/a/T.png">', 'www.upb.de'),  # (e)
    ('<p>[ref]: {u}/a/T</p>', '[ref]: www.upb.de'),  # (d)
    ('<a href="https://example.org/x" title="{u}/download/(ProbeToken)">Extern</a>', '[Extern](https://example.org/x)'),
    ('<img src="https://example.org/b.png" alt="B" title="{u}/a/T">', '[B](https://example.org/b.png)'),  # (f)
], ids=['label', 'no_label', 'label_url', 'text', 'autolink', 'alt', 'image', 'reference', 'title_a', 'title_img'])
def test_public_university_links_only_by_host_mc28(scheme, html, expected):
    result = markdown(html.format(u=scheme + HOST), SecretRegister())
    assert result == expected + '\n'
    assert not any(part in result for part in DROPPED)


@pytest.mark.parametrize("broken", ["https://[kaputt", "http://[::1", "//[x/y"])
def test_invalid_url_keeps_label_and_text_mcr_r6(broken):
    """Review round 2, MCR-R6: a URL that cannot be resolved is a removed link; its label and the rest stay."""
    html = (f'<p>Vorher <a href="{broken}">Kaputt</a> <img src="{broken}" alt="Plan"> '
            '<img src="https://panda.uni-paderborn.de/pluginfile.php/1/mod_label/intro/bild.png" alt="Bild"> nachher</p>')
    assert markdown(html, SecretRegister()) == (
        'Vorher Kaputt Plan [Bild](https://panda.uni-paderborn.de/pluginfile.php/1/mod_label/intro/bild.png) nachher\n')
