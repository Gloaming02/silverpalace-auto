from privacy import scrub, private

def test_variants_masked():
    for raw in ['UID：1234567890', 'U丨D：1234567890', '引D：1234567890', 'JID：1234567890', 'uid 1234567890']:
        assert '1234567890' not in scrub(raw), raw

def test_scores_kept():
    assert scrub('14/14 35535 / 37500 出弃') == '14/14 35535 / 37500 出弃'

def test_private_lines():
    assert private(dict(t='引D：1234567890', cx=900, cy=60))
    assert private(dict(t='113ms', cx=100, cy=1050))
    assert not private(dict(t='恐惧：传闻+50', cx=900, cy=300))
