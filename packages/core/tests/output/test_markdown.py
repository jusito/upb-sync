import secrets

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
