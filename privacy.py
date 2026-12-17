"""Account-id scrubbing shared by every place that writes OCR text to disk.
Old OCR reads 'UID' as U丨D / 引D / JID, so a label match alone leaks the number:
mask any long digit run (scores and prices never reach 8 digits) as well."""
import re
LONG = re.compile(r'\d{8,}')
LABEL = re.compile(r'(?i)(?:UID|U[丨|lI1]D|[引J]ID|[引J]D)\s*[:：]?\s*\S*')

def scrub(text):
    return LONG.sub('<id>', LABEL.sub('UID:****', str(text)))

def private(line):
    """An OCR line (dict with t, cx, cy) that should never be kept."""
    t = line['t']
    return bool(LONG.search(t) or LABEL.search(t)) or (line['cx'] < 420 and line['cy'] > 1035)
