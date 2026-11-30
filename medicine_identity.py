"""Product spelling normalization only. Strength units, decimal points and release suffixes survive."""
import re
import unicodedata

FORMS = {'t.':'tablet','tab':'tablet','tab.':'tablet','tabs':'tablet','tablet':'tablet','tablets':'tablet',
         'c.':'capsule','cap':'capsule','cap.':'capsule','capsule':'capsule','capsules':'capsule',
         'syr':'syrup','syr.':'syrup','syp':'syrup','syp.':'syrup','syrup':'syrup',
         'inj':'injection','inj.':'injection','injection':'injection','drops':'drops','suspension':'suspension'}

def normalize(text):
    value=unicodedata.normalize('NFKC',text).casefold()
    value=value.translate(str.maketrans({'–':'-','—':'-','µ':'μ'}))
    # Hyphens in brand spellings are cosmetic. Slashes, units and decimal strengths are meaningful.
    value=re.sub(r'(?<=[a-z])-(?=[a-z0-9])',' ',value)
    value=re.sub(r'(?<=\d)\s*(mg|mcg|ml|iu)\b',r' \1',value)
    value=re.sub(r'(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])',' ',value)
    value=re.sub(r'\s*([/+])\s*',r'\1',value)
    return ' '.join(value.split()).strip()

def split_form(name):
    value=normalize(name);form=None
    words=value.split()
    if words and words[0] in FORMS:
        form=FORMS[words.pop(0)]
    if words and words[-1] in FORMS:
        trailing=FORMS[words.pop()]
        if form and form!=trailing:return ' '.join(words),'conflicting_forms'
        form=trailing
    return ' '.join(words),form
